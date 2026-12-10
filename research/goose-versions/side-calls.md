# Goose 1.61.1: requests other than the main loop's

| Request | When | Where | Seen |
|---|---|---|---|
| `GET <OPENAI_HOST>/v1/models` with the bearer key | at start, built-in `openai` provider, `GOOSE_CONTEXT_LIMIT` unset (it looks the model's context limit up) | the model endpoint | `g1`, `s1`; not with `GOOSE_CONTEXT_LIMIT` (`s2`) nor with a declarative provider (`p2`, `p3`) |
| models.dev catalog | at start | `https://models.dev` (DNS seen, refused) | every run; fails silently offline; does not change the request bytes in our runs |
| Session naming | after the first user messages (≤ 3), **only without a recipe**: `maybe_update_name` names a recipe session after `recipe.title` ("runtime-task") with no model call | the model endpoint (session or fast model) | none (Harbor uses a recipe) |
| Compaction | context past 80 % of the limit, before the next request | the model endpoint, same model, in-thread | `s2` (`compaction.md`) |
| Telemetry | **opt-in** (PostHog, `https://us.i.posthog.com/capture/`): off unless the user chose it (`GOOSE_TELEMETRY_ENABLED`); `GOOSE_TELEMETRY_OFF=1` forces off | PostHog | none |

So in Harbor's recipe run the only extra requests are the `/models` probe (with Harbor's env) and compaction. Nothing
is sent after the final answer: the process exits right after it (`s1`: exit 0, 0.4 s after the last reply).

The "smaller model for summaries/titles" from earlier Goose versions (`GOOSE_LEAD_MODEL` / fast model) is not used in
this setup: naming is skipped for recipes and compaction uses the session's provider and model
(`GooseCompactionModel::new(provider, model_config)`).
