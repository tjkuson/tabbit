import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Json
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import break_category as crud
from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_break as judge_break_crud
from tabbit.database.operations import judge_score as score_crud
from tabbit.database.operations import tag as tag_crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.break_category import TabbitBreakCategoryNameTakenError
from tabbit.database.operations.break_category import (
    TabbitBreakCategorySequenceTakenError,
)
from tabbit.database.operations.break_category import TabbitBreakDrawnError
from tabbit.database.operations.break_category import TabbitBreakMadeError
from tabbit.database.operations.break_category import TabbitRoundsNotFoundError
from tabbit.database.operations.breaks import TabbitBreakProposalOutOfDateError
from tabbit.database.operations.breaks import TabbitEarlierBreakNotMadeError
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.breaks import TabbitTeamInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.tag import TabbitTagsNotFoundError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.break_category import BreakCategoryCreate
from tabbit.database.schemas.break_category import BreakCategoryPatch
from tabbit.database.schemas.breaks import EligibleTeam
from tabbit.database.schemas.breaks import MadeBreak
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tag import Tag
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakProposal
from tabbit.debating.breaks import BreaksEarlier
from tabbit.debating.breaks import Contender
from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import EveryTeam
from tabbit.debating.breaks import Excluded
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import Speakers
from tabbit.debating.breaks import TabbitTagRuleError
from tabbit.debating.breaks import TabbitTooFewContendersError
from tabbit.debating.breaks import TagRule
from tabbit.debating.breaks import UndecidedTies
from tabbit.debating.breaks import Withdrew
from tabbit.debating.elimination import TabbitBreakSizeError
from tabbit.debating.formats import Format
from tabbit.debating.formats import Prospect
from tabbit.debating.formats import australs
from tabbit.debating.formats import wsdc
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.rounds import RoundKind
from tabbit.http.api.schemas.breaks import BreakChoice
from tabbit.http.api.schemas.fields import BreakSize
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_break_sizes
from tabbit.http.views.formats import describe_scores
from tabbit.http.views.templating import templates

breaks_router: Final = APIRouter(prefix="/tournaments/{slug}")


@final
@dataclass(frozen=True, slots=True)
class Tie:
    """Level teams, in the order that the tab director chose if it is decided."""

    rank: int
    teams: Sequence[Team]
    is_decided: bool


@final
class BreakCategoryForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    sequence: PositiveInt64
    size: BreakSize
    multiple_breaks: MultipleBreaks
    eligible_teams: Literal["every_team"] | Speakers
    tag_ids: list[PositiveInt64] = []

    @classmethod
    def from_schema(cls, category: BreakCategory) -> Self:
        eligibility = category.eligibility
        match eligibility:
            case EveryTeam():
                eligible_teams = "every_team"
                tag_ids = []
            case TagRule():
                eligible_teams = eligibility.speakers
                tag_ids = sorted(eligibility.tag_ids)
            case _:  # pragma: no cover
                assert_never(eligibility)
        return cls(
            name=category.name,
            sequence=category.sequence,
            size=category.bracket.team_count,
            multiple_breaks=category.multiple_breaks,
            eligible_teams=eligible_teams,
            tag_ids=tag_ids,
        )

    def to_eligibility(self) -> Eligibility:
        """Build the rule for who is eligible.

        Raises:
            TabbitTagRuleError: If the rule is about tags, and none is ticked.
        """
        match self.eligible_teams:
            case "every_team":
                return EveryTeam()
            case Speakers():
                return TagRule(
                    speakers=self.eligible_teams,
                    tag_ids=frozenset(self.tag_ids),
                )
            case _:  # pragma: no cover
                assert_never(self.eligible_teams)


@final
class BreakRoundsForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_ids: list[PositiveInt64] = []


@final
class ExcludedTeamForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: PositiveInt64


@final
class BreakForm(BaseModel):
    """The break as the page proposed it."""

    model_config = ConfigDict(extra="forbid")

    choice: Json[BreakChoice]


@final
class JudgeBreakForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_ids: list[PositiveInt64] = []


async def _get_category(
    tournament: TournamentDep,
    category_id: PositiveInt64,
    session: SessionDep,
) -> BreakCategory:
    category = await crud.get_break_category(session, category_id)
    if category is None or category.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return category


type BreakCategoryDep = Annotated[BreakCategory, Depends(_get_category)]


@breaks_router.get("/breaks")
async def breaks_page(
    request: Request,
    tournament: TournamentDep,
    session: SessionDep,
) -> Response:
    categories = await crud.list_break_categories(session, tournament.id)
    context = await _breaks_context(session, tournament, categories)
    sequences = [category.sequence for category in categories]
    return templates.TemplateResponse(
        request=request,
        name="breaks.html",
        context={
            **context,
            "refusal": None,
            "fields": {
                "name": "",
                "sequence": max(sequences, default=0) + 1,
                "size": "",
                "multiple_breaks": MultipleBreaks.FORBIDDEN.value,
                "eligible_teams": "every_team",
                "tag_ids": [],
            },
        },
    )


@breaks_router.post("/breaks")
async def add_break_category(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[BreakCategoryForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        category_create = BreakCategoryCreate(
            tournament_id=tournament.id,
            name=form.name,
            sequence=form.sequence,
            size=form.size,
            multiple_breaks=form.multiple_breaks,
            eligibility=form.to_eligibility(),
        )
        await crud.create_break_category(session, category_create)
    except TabbitTagsNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except (
        TabbitTagRuleError,
        TabbitBreakSizeError,
        TabbitBreakCategoryNameTakenError,
        TabbitBreakCategorySequenceTakenError,
    ) as exc:
        categories = await crud.list_break_categories(
            session,
            tournament.id,
        )
        context = await _breaks_context(session, tournament, categories)
        return templates.TemplateResponse(
            request=request,
            name="breaks.html",
            context={
                **context,
                "refusal": _describe_refusal(exc, form, tournament.format),
                "fields": form.model_dump(mode="json"),
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("breaks_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@breaks_router.get("/breaks/{category_id:int}")
async def break_category_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    category: BreakCategoryDep,
    session: SessionDep,
    order: Annotated[list[PositiveInt64], Query(default_factory=list)],
) -> Response:
    """Show a category's break. `order` has level teams in the order chosen for them."""
    choices = [order] if len(order) > 0 else []
    if len(set(order)) < len(order):
        refusal = "Each of the level teams needs a place of its own."
    else:
        refusal = None
    context = await _category_context(session, tournament, rounds, category, choices)
    return templates.TemplateResponse(
        request=request,
        name="break_category.html",
        context={
            **context,
            "refusal": refusal,
            "fields": BreakCategoryForm.from_schema(category).model_dump(mode="json"),
        },
    )


@breaks_router.post("/breaks/{category_id:int}")
async def change_break_category(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    category: BreakCategoryDep,
    form: Annotated[BreakCategoryForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        category_patch = BreakCategoryPatch(
            name=form.name,
            sequence=form.sequence,
            size=form.size,
            multiple_breaks=form.multiple_breaks,
            eligibility=form.to_eligibility(),
        )
        await crud.patch_break_category(session, category.id, category_patch)
    except TabbitTagsNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except (
        TabbitTagRuleError,
        TabbitBreakSizeError,
        TabbitBreakCategoryNameTakenError,
        TabbitBreakCategorySequenceTakenError,
        TabbitBreakMadeError,
    ) as exc:
        context = await _category_context(session, tournament, rounds, category, [])
        return templates.TemplateResponse(
            request=request,
            name="break_category.html",
            context={
                **context,
                "refusal": _describe_refusal(exc, form, tournament.format),
                "fields": form.model_dump(mode="json"),
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return _redirect_to_category(request, tournament, category)


@breaks_router.post("/breaks/{category_id:int}/delete")
async def remove_break_category(
    request: Request,
    tournament: TournamentDep,
    category: BreakCategoryDep,
    session: SessionDep,
) -> Response:
    try:
        await crud.delete_break_category(session, category.id)
    except TabbitBreakDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("breaks_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@breaks_router.post("/breaks/{category_id:int}/rounds")
async def choose_break_rounds(
    request: Request,
    tournament: TournamentDep,
    category: BreakCategoryDep,
    form: Annotated[BreakRoundsForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        category_patch = BreakCategoryPatch(round_ids=frozenset(form.round_ids))
        await crud.patch_break_category(session, category.id, category_patch)
    except (
        TabbitBreakDrawnError,
        TabbitRoundsNotFoundError,
        TabbitRoundDrawnError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return _redirect_to_category(request, tournament, category)


@breaks_router.post("/breaks/{category_id:int}/excluded-teams")
async def exclude_team(
    request: Request,
    tournament: TournamentDep,
    category: BreakCategoryDep,
    form: Annotated[ExcludedTeamForm, Form()],
    session: SessionDep,
) -> Response:
    excluded_team_ids = category.excluded_team_ids | {form.team_id}
    category_patch = BreakCategoryPatch(excluded_team_ids=excluded_team_ids)
    try:
        await crud.patch_break_category(session, category.id, category_patch)
    except TabbitTeamsNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return _redirect_to_category(request, tournament, category)


@breaks_router.post("/breaks/{category_id:int}/excluded-teams/{team_id:int}/delete")
async def include_team(
    request: Request,
    tournament: TournamentDep,
    category: BreakCategoryDep,
    team_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    excluded_team_ids = category.excluded_team_ids - {team_id}
    category_patch = BreakCategoryPatch(excluded_team_ids=excluded_team_ids)
    await crud.patch_break_category(session, category.id, category_patch)
    return _redirect_to_category(request, tournament, category)


@breaks_router.post("/breaks/{category_id:int}/break")
async def make_break(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    category: BreakCategoryDep,
    form: Annotated[BreakForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await breaks_crud.make_break(
            session,
            category.id,
            team_ids=form.choice.team_ids,
            ties=form.choice.ties,
        )
    except (
        TabbitBreakDrawnError,
        TabbitPreliminaryRoundUnfinishedError,
        TabbitEarlierBreakNotMadeError,
        TabbitTooFewContendersError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitBreakProposalOutOfDateError:
        refusal = (
            "The standings give another break since you opened the page. Check who "
            "breaks now."
        )
        return await _refuse(
            request,
            session,
            tournament,
            rounds,
            category,
            refusal,
            form.choice.ties,
        )
    except TabbitTeamInDrawnBreakError as exc:
        teams = await team_crud.list_team_details(session, tournament.id)
        names = ", ".join(team.name for team in teams if team.id in exc.team_ids)
        refusal = (
            "This break cannot take a team from a later break that is drawn and "
            f"forbids multiple breaks: {names}."
        )
        return await _refuse(
            request,
            session,
            tournament,
            rounds,
            category,
            refusal,
            form.choice.ties,
        )

    return _redirect_to_category(request, tournament, category)


@breaks_router.post("/breaks/{category_id:int}/break/delete")
async def remove_break(
    request: Request,
    tournament: TournamentDep,
    category: BreakCategoryDep,
    session: SessionDep,
) -> Response:
    try:
        await breaks_crud.delete_break(session, category.id)
    except TabbitBreakDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return _redirect_to_category(request, tournament, category)


@breaks_router.get("/judge-break")
async def judge_break_page(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    session: SessionDep,
) -> Response:
    judges = await judge_crud.list_judges(session, tournament.id)
    breaking = await judge_break_crud.list_breaking_judges(session, tournament.id)
    scores = await score_crud.list_scores_after_preliminary_rounds(
        session,
        tournament.id,
    )
    return templates.TemplateResponse(
        request=request,
        name="judge_break.html",
        context={
            "tournament": tournament,
            "judges": judges,
            "scores": scores,
            "institution_names": {
                institution.id: institution.name for institution in institutions
            },
            "breaking_ids": {judge.id for judge in breaking},
        },
    )


@breaks_router.post("/judge-break")
async def save_judge_break(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[JudgeBreakForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await judge_break_crud.set_judge_break(
            session,
            tournament.id,
            set(form.judge_ids),
        )
    except TabbitJudgesNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_break_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


def _describe_refusal(
    exc: TabbitTagRuleError
    | TabbitBreakSizeError
    | TabbitBreakCategoryNameTakenError
    | TabbitBreakCategorySequenceTakenError
    | TabbitBreakMadeError,
    form: BreakCategoryForm,
    format_: Format,
) -> str:
    match exc:
        case TabbitTagRuleError():
            return "Tick at least one tag for a rule about tags."
        case TabbitBreakSizeError():
            return describe_break_sizes(form.size, format_.rules.bracket_kind)
        case TabbitBreakCategoryNameTakenError():
            return f'There is already a break category called "{form.name}".'
        case TabbitBreakCategorySequenceTakenError():
            return f"Another break category is already number {form.sequence}."
        case TabbitBreakMadeError():
            return "The break has been made, so its size cannot change."
        case _:  # pragma: no cover
            assert_never(exc)


def _redirect_to_category(
    request: Request,
    tournament: Tournament,
    category: BreakCategory,
) -> Response:
    return RedirectResponse(
        request.url_for(
            "break_category_page",
            slug=tournament.slug,
            category_id=category.id,
        ),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _refuse(
    request: Request,
    session: AsyncSession,
    tournament: Tournament,
    rounds: list[RoundDetails],
    category: BreakCategory,
    refusal: str,
    choices: Sequence[Sequence[int]],
) -> Response:
    context = await _category_context(session, tournament, rounds, category, choices)
    return templates.TemplateResponse(
        request=request,
        name="break_category.html",
        context={
            **context,
            "refusal": refusal,
            "fields": BreakCategoryForm.from_schema(category).model_dump(mode="json"),
        },
        status_code=http.HTTPStatus.CONFLICT,
    )


async def _breaks_context(
    session: AsyncSession,
    tournament: Tournament,
    categories: Sequence[BreakCategory],
) -> dict[str, object]:
    tags = await tag_crud.list_tags(session, tournament.id)
    breaking_judges = await judge_break_crud.list_breaking_judges(
        session,
        tournament.id,
    )
    return {
        "tournament": tournament,
        "categories": categories,
        "tags": tags,
        "breaking_judge_count": len(breaking_judges),
        "eligibility_in_words": {
            category.id: _describe_eligibility(category.eligibility, tags)
            for category in categories
        },
    }


def _describe_eligibility(eligibility: Eligibility, tags: Sequence[Tag]) -> str:
    match eligibility:
        case EveryTeam():
            return "Every team"
        case TagRule():
            return _describe_tag_rule(eligibility, tags)
        case _:  # pragma: no cover
            assert_never(eligibility)


def _describe_tag_rule(rule: TagRule, tags: Sequence[Tag]) -> str:
    names = " or ".join(tag.name for tag in tags if tag.id in rule.tag_ids)
    match rule.speakers:
        case Speakers.EVERY:
            return f"Every speaker is {names}"
        case Speakers.ONLY_SOME:
            return f"Some speakers, but not all, are {names}"
        case _:  # pragma: no cover
            assert_never(rule.speakers)


def _describe_prospect(prospect: Prospect, category_names: Mapping[int, str]) -> str:
    match prospect:
        case Contender():
            return "Yes"
        case Excluded():
            return "No, excluded"
        case BreaksEarlier():
            return f"No, breaks in {category_names[prospect.category_id]}"
        case wsdc.TooManySubstitutes():
            return "No, too many substitute speeches"
        case australs.TooManyIronPersonRounds():
            return "No, iron-person in too many rounds"
        case australs.IronPersonWithoutPermission():
            return "No, iron-person without permission"
        case Withdrew():
            return "No, withdrew from the tournament"
        case _:  # pragma: no cover
            assert_never(prospect)


def _describe_proposal(
    proposal: BreakProposal,
    eligible: Sequence[EligibleTeam],
    choices: Sequence[Sequence[int]],
) -> dict[str, object]:
    """Say what the tab director has to choose, or else who breaks."""
    entries = {entry.team.id: entry for entry in eligible}
    ties = [
        Tie(
            rank=entries[tie[0]].standing.rank,
            teams=[entries[team_id].team for team_id in tie],
            is_decided=isinstance(proposal, Break),
        )
        for tie in proposal.ties
    ]
    tied_ids = {team_id for tie in proposal.ties for team_id in tie}
    chosen_already = {
        "ties": ties,
        "other_choices": [
            team_id
            for choice in choices
            for team_id in choice
            if team_id not in tied_ids
        ],
    }
    match proposal:
        case UndecidedTies():
            return {**chosen_already, "is_decided": False}
        case Break():
            return {
                **chosen_already,
                "is_decided": True,
                "proposed": proposal,
                "choice": BreakChoice(
                    team_ids=[*proposal.team_ids],
                    ties=[[*tie] for tie in proposal.ties],
                ),
            }
        case _:  # pragma: no cover
            assert_never(proposal)


async def _category_context(
    session: AsyncSession,
    tournament: Tournament,
    rounds: list[RoundDetails],
    category: BreakCategory,
    choices: Sequence[Sequence[int]],
) -> dict[str, object]:
    """Gather what the page of a category shows.

    `choices` has the orders that the tab director is choosing for level teams. Those of
    a break that has been made count until there are others.
    """
    tags = await tag_crud.list_tags(session, tournament.id)
    teams = await team_crud.list_team_details(session, tournament.id)
    categories = await crud.list_break_categories(session, tournament.id)
    category_break = await breaks_crud.load_category_break(session, category.id)
    eligible = category_break.eligible
    is_drawn = await crud.is_break_drawn(session, category.id)
    is_waiting_for_earlier_break = await breaks_crud.is_waiting_for_earlier_break(
        session,
        category,
    )
    category_names = {other.id: other.name for other in categories}
    drawn_rounds = [
        round_
        for round_ in rounds
        if round_.id in category.round_ids and round_.progress.is_drawn
    ]
    last_drawn = max((round_.sequence for round_ in drawn_rounds), default=0)
    unfinished_rounds = [
        round_
        for round_ in rounds
        if round_.kind == RoundKind.PRELIMINARY and not round_.progress.is_finished
    ]
    contender_ids = {
        entry.team.id for entry in eligible if entry.prospect == Contender()
    }
    made = category_break.made
    can_be_made = (
        not is_drawn
        and len(unfinished_rounds) == 0
        and not is_waiting_for_earlier_break
        and len(contender_ids) >= category.bracket.team_count
    )
    if can_be_made:
        if len(choices) == 0 and isinstance(made, MadeBreak):
            choices = made.record.ties
        proposal = await breaks_crud.propose_break(session, category.id, choices)
        proposed = _describe_proposal(proposal, eligible, choices)
    else:
        proposed = {}
    return {
        "tournament": tournament,
        "category": category,
        "tags": tags,
        "teams": teams,
        "excluded": [team for team in teams if team.id in category.excluded_team_ids],
        "drawn_rounds": drawn_rounds,
        "rounds_to_choose": [
            round_
            for round_ in rounds
            if round_.kind == RoundKind.ELIMINATION
            and not round_.progress.is_drawn
            and round_.sequence > last_drawn
        ],
        "unfinished_rounds": unfinished_rounds,
        "is_waiting_for_earlier_break": is_waiting_for_earlier_break,
        "break_round_count": len(category.bracket.rounds),
        "eligible": eligible,
        "scores": {
            entry.team.id: describe_scores(entry.standing) for entry in eligible
        },
        "can_break": {
            entry.team.id: _describe_prospect(entry.prospect, category_names)
            for entry in eligible
        },
        "contender_ids": contender_ids,
        "team_names": {team.id: team.name for team in teams},
        "made": made,
        "is_made": isinstance(made, MadeBreak),
        "is_drawn": is_drawn,
        "can_be_made": can_be_made,
        **proposed,
    }
