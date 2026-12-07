from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import api_error
from app.database import get_db
from app.models import Chunk, Evidence, Run, Step, SubQuestion
from app.orchestrator.runner import Runner
from app.orchestrator.state import ACTIVE_STATUSES, RunStatus
from app.schemas import (
    EvidenceOut,
    OutlineUpdate,
    RunCreate,
    RunDetail,
    RunSummary,
    StepOut,
    SubQuestionOut,
)

router = APIRouter(prefix="/api/runs", tags=["runs"])


def get_runner(request: Request) -> Runner:
    return request.app.state.runner


def llm_ready(request: Request) -> bool:
    return bool(request.app.state.llm_ready)


async def _load_run(session: AsyncSession, run_id: str) -> Run:
    run = await session.get(Run, run_id)
    if run is None:
        raise api_error(404, "run_not_found", "运行不存在")
    return run


@router.post("", status_code=201, response_model=RunSummary)
async def create_run(
    payload: RunCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    runner: Runner = Depends(get_runner),
):
    topic = payload.topic.strip()
    if not topic:
        raise api_error(400, "empty_topic", "主题不能为空")
    if not llm_ready(request):
        raise api_error(500, "llm_not_configured", "未配置 DEEPSEEK_API_KEY")
    chunk_count = (await session.execute(select(func.count(Chunk.id)))).scalar_one()
    if chunk_count == 0:
        raise api_error(400, "empty_library", "资料库为空，请先上传文档")
    if runner.is_busy():
        raise api_error(409, "busy", "已有执行中的调研")
    run = Run(topic=topic, status=RunStatus.PENDING.value)
    session.add(run)
    await session.commit()
    await session.refresh(run)
    runner.start_planning(run.id)
    return RunSummary.model_validate(run)


@router.get("", response_model=list[RunSummary])
async def list_runs(session: AsyncSession = Depends(get_db)):
    rows = (
        await session.execute(select(Run).order_by(Run.created_at.desc()))
    ).scalars().all()
    return [RunSummary.model_validate(row) for row in rows]


async def build_run_detail(session: AsyncSession, run: Run) -> RunDetail:
    questions = (
        await session.execute(
            select(SubQuestion).where(SubQuestion.run_id == run.id).order_by(SubQuestion.position)
        )
    ).scalars().all()
    steps = (
        await session.execute(select(Step).where(Step.run_id == run.id).order_by(Step.position))
    ).scalars().all()
    evidence = (
        await session.execute(select(Evidence).where(Evidence.run_id == run.id).order_by(Evidence.rank))
    ).scalars().all()
    summary = RunSummary.model_validate(run)
    return RunDetail(
        **summary.model_dump(),
        error_message=run.error_message,
        report_markdown=run.report_markdown,
        review_issues=run.review_issues,
        sub_questions=[SubQuestionOut.model_validate(row) for row in questions],
        steps=[StepOut.model_validate(row) for row in steps],
        evidence=[EvidenceOut.model_validate(row) for row in evidence],
    )


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: str, session: AsyncSession = Depends(get_db)):
    run = await _load_run(session, run_id)
    return await build_run_detail(session, run)


@router.put("/{run_id}/outline", response_model=list[SubQuestionOut])
async def update_outline(
    run_id: str, payload: OutlineUpdate, session: AsyncSession = Depends(get_db)
):
    run = await _load_run(session, run_id)
    if run.status != RunStatus.AWAITING_OUTLINE.value:
        raise api_error(409, "invalid_state", "只有待确认大纲的运行可以修改")
    cleaned: list[str] = []
    for item in payload.sub_questions:
        text = item.strip()
        if text and text not in cleaned:
            cleaned.append(text)
    if not 1 <= len(cleaned) <= 8:
        raise api_error(400, "invalid_outline", "子问题数量必须在 1-8 之间")
    await session.execute(delete(SubQuestion).where(SubQuestion.run_id == run_id))
    rows = [
        SubQuestion(run_id=run_id, position=index, text=text, origin="user")
        for index, text in enumerate(cleaned)
    ]
    session.add_all(rows)
    await session.commit()
    return [SubQuestionOut.model_validate(row) for row in rows]


@router.post("/{run_id}/resume", status_code=202)
async def resume_run(
    run_id: str,
    session: AsyncSession = Depends(get_db),
    runner: Runner = Depends(get_runner),
):
    run = await _load_run(session, run_id)
    if run.status != RunStatus.AWAITING_OUTLINE.value:
        raise api_error(409, "invalid_state", "当前状态不允许继续执行")
    runner.start_pipeline(run_id)
    return {"status": RunStatus.RESEARCHING.value}


@router.post("/{run_id}/cancel", status_code=202)
async def cancel_run(
    run_id: str,
    session: AsyncSession = Depends(get_db),
    runner: Runner = Depends(get_runner),
):
    run = await _load_run(session, run_id)
    status = RunStatus(run.status)
    if status == RunStatus.AWAITING_OUTLINE:
        await runner.cancel_idle(run_id)
    elif status in ACTIVE_STATUSES:
        runner.cancel(run_id)
    else:
        raise api_error(409, "invalid_state", "当前状态不允许取消")
    return {"status": "cancelling"}


@router.delete("/{run_id}", status_code=204)
async def delete_run(
    run_id: str,
    session: AsyncSession = Depends(get_db),
    runner: Runner = Depends(get_runner),
):
    run = await _load_run(session, run_id)
    if RunStatus(run.status) in ACTIVE_STATUSES:
        raise api_error(409, "invalid_state", "执行中的调研不能删除")
    await session.delete(run)
    await session.commit()


@router.get("/{run_id}/report.md", response_class=PlainTextResponse)
async def download_report(run_id: str, session: AsyncSession = Depends(get_db)):
    run = await _load_run(session, run_id)
    if run.status != RunStatus.DONE.value or not run.report_markdown:
        raise api_error(409, "invalid_state", "报告尚未生成")
    return PlainTextResponse(
        run.report_markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="report-{run_id}.md"'},
    )
