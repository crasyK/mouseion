# Where the world ends and the harness begins

The cut is `GenericAgent.obs_preprocessor(obs)`: what BrowserGym's env hands it (raw `dom_object`,
`axtree_object`, `extra_element_properties`, `goal_object`, `focused_element_bid`, `last_action`,
`last_action_error`, …) is the world and goes to the world log; everything after (serializing, pruning, the prompt,
parsing the reply) is harness code. The env's step results (reward, terminated, truncated) are world too. No Harbor;
the runner is AgentLab's own `ExpArgs` loop in a container.
