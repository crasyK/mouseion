# Stagehand 4.5.0: prompt assembly

All texts come from `packages/extension/prompt.ts`; the entry holds them as `texts.yaml`, written by Stagehand's own
builders (`harnesses/stagehand/4.5.0/checks/build_texts.ts`). Every request is one system message and one user message.

| Call | System (builder) | User (builder) | Values |
|---|---|---|---|
| Act | `buildActSystemPrompt(systemPrompt)` | `buildObserveUserMessage(buildActPrompt(instruction, all methods, variables), tree)` | the act instruction, the tree |
| Act, step two | the same | `buildObserveUserMessage(buildStepTwoPrompt(instruction, describeAction(first), all but selectOptionFromDropdown, variables), tree diff)` | the instruction, `method: …, description: …, arguments: …` of the first action, the diff of the two trees (the whole new tree when the diff is empty) |
| Observation | `buildObserveSystemPrompt(systemPrompt, all methods, variables)` | `buildObserveUserMessage(instruction, tree)` | the instruction (or the default "Find elements that can be used for any future actions…"), the tree |
| Extraction | `buildExtractSystemPrompt(false, systemPrompt, screenshot?)` | `buildExtractUserPrompt(instruction, tree, false, screenshot?)` | the instruction, the tree |
| Metadata | `buildMetadataSystemPrompt()` | `buildMetadataPrompt(instruction, extraction)` | the instruction, `JSON.stringify(parsed extraction, null, 2)` |

- The act, observe and extract system texts are collapsed to single spaces (`.replace(/\s+/g, " ")`), so the act and
  observe texts begin with a space; the metadata text keeps its newlines.
- `systemPrompt` (Stagehand.create's `systemPrompt`) adds a "# Custom Instructions Provided by the User" block; the
  run sets none, so the blocks are empty. `variables` add a variables sentence; the run sets none.
- "Supported actions" lists the enum `SupportedUnderstudyAction` in order: click, fill, type, press, scrollTo,
  nextChunk, prevChunk, selectOptionFromDropdown, hover, doubleClick, dragAndDrop.
- No date, model name, OS or path appears anywhere: no host values beyond the call's inputs.
- The tree is the hybrid accessibility snapshot (`understudy/a11y/snapshot/capture.ts`): `[frame-backendNodeId] role:
  name` lines indented by depth (`world.md`).
