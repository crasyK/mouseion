# Prompt assembly (AgentLab 0.4.2, GenericAgent, FLAGS_GPT_4o for MiniWoB)

Every step sends a **fresh** two-message request; nothing of earlier requests is replayed as messages.

1. `system`: `dp.SystemPrompt().prompt` (`system-prompt-0.4.2.txt`), a plain string.
2. `user`: a list of five `{"type":"text","text":…}` parts, in this order (`MainPrompt._prompt`, a `Discussion`
   that is never merged before sending):
   - **instructions**: `GoalInstructions` header ("# Instructions …");
   - **goal**: the task's goal text alone (`obs["goal_object"]` text);
   - **main**: `# Observation of current step:` with `## HTML:` (pruned DOM, `use_html` True) and `## AXTree:`
     (flattened accessibility tree with `bid`, `visible`, `clickable` tags), `## Focused element:`, the
     `## Error from previous action:` section only when the last action failed, then `# History of interaction
     with the task:` (one `## step i` block with `<action>` per earlier step; `use_think_history` False so no
     thoughts), `# Action space:` (the `miniwob_all` set: noop + 10 actions, one action per answer) and the hints;
   - **abstract example** and **concrete example** of the answer format (`<think>`, `<action>`).

What each flag turns on: `obs.use_html`, `use_ax_tree`, `use_focused_element`, `use_error_logs`, `use_history`,
`use_past_error_logs` False, `use_action_history` True, `use_think_history` False, `extract_visible_tag`,
`extract_clickable_tag`, `filter_visible_elements_only` False, `action.multiaction` False, `use_thinking` True,
`use_abstract_example`, `use_concrete_example`, `use_hints`, `be_cautious`, no memory, no criticism, no plan.

The observation's texts are made by AgentLab's `obs_preprocessor` from BrowserGym's raw `dom_object` and
`axtree_object` (`flatten_dom_to_str`, `prune_html`, `flatten_axtree_to_str`). That serializer is harness code;
the rebuild runs a vendored copy in a side Python (`harnesses/agentlab/0.4.2/side.py`).
