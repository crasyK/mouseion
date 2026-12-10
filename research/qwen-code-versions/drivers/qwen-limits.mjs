const m = await import('/tmp/claude-1000/-home-mark-research/1418af0b-126a-4c4b-b9ef-b82dde03ca5b/scratchpad/qwen-npm/x/package/chunks/chunk-TAAJ7TDB.js');
for (const id of ['kit.glm-5.3-flash','zai-org/GLM-5.3-Flash:zai-org','glm-5.3-flash','openai/kit.glm-5.3-flash']) {
  console.log(id, '->', m.normalize(id), 'input', m.tokenLimit(id,'input'), 'output', m.tokenLimit(id,'output'), 'explicitOut', m.hasExplicitOutputLimit?.(id), 'ceiling', m.defaultOutputCeiling?.(id));
}
