# Memory

None across episodes. Within an episode the "memory" is the action history (`## step i` blocks) the prompt rebuilds
each step; `use_memory`, `use_think_history` and `use_plan` are off in FLAGS_GPT_4o.
