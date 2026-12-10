# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/hand_specialized.py.full-set.
# Hand labels for the 19 specialized runners' blocks (study Q1 addendum, 2026-12-10; round S3's four the same day): (entry, file regex, name regex) -> (category, kind, destination).
# First match wins; applied to every block (small blocks too), before the rule. Categories and sub-rules: docs/runner-anatomy.md.
M='mechanics';H='harness'
W=('wire',H,'entry');ST=('stream',H,'entry');TO=('tools',H,'entry');TL=('tools',H,'library');LO=('loop',H,'entry');LS=('loop',H,'spec')
SI=('side',H,'entry');CE=('compaction',H,'entry');CS=('compaction',H,'spec');HO=('host',H,'library');HE=('host',H,'entry')
RP=('replay',M,'library');RE=('replay',M,'entry');GL=('glue',M,'entry');GLL=('glue',M,'library');RT=('retry',H,'library');LV=('live',M,'library');RR=('report',M,'entry')
HAND=[
# all entries
('*','.*',r'^Expr:',GL),
('*','.*',r'^(World|WorldLog|World\..*|WorldOrder.*|_Task)$',RP),
('*','.*',r'^(Pool|Pool\..*|Replay|Replay\..*|replay.*|threads_of|commands_of|classify|readWorld|arrangements)$',RP),
('*','.*',r'^live$',LV),
('*','.*',r'^(piReasons|coercePrimitive|piCoerce)$',TL),   # pi-schema / pi-ai validator wording (third party)
# agentlab
('agentlab','side.py',r'^(flatten_dom_to_str|_get_coord_str|_process_bid|prune_html|serialize|flatten_axtree.*|NamedArgument)',TO),
('agentlab','side.py',r'^(_build_highlevel_action_parser|to_python_code_check|extract_html_tags|parse_html_tags|parse_answer|parse)$',LO),
('agentlab','run.py',r'^(Side|side_python)$',GL),
('agentlab','texts.py',r'.*',HE),
('agentlab','wire.py',r'^answered$',ST),
# aide
('aide','run.py',r'^(Side)$',GL),('aide','run.py',r'^Aide\.on_review$',LO),('aide','run.py',r'^(same_death|valid_python)$',RR),
('aide','tree.py',r'^naturaldelta$',TL),('aide','tree.py',r'^(Expr|import)',GL),('aide','tree.py',r'.*',LO),
('aide','world.py',r'^(extract_code)$',LO),('aide','world.py',r'^main$',GLL),('aide','world.py',r'.*',TO),
# browser-use
('browser-use','pai.py',r'^estimate$',CS),('browser-use','pai.py',r'^History$',CE),('browser-use','pai.py',r'^(Part|Message|response_of|plain|pi)$',W),
('browser-use','run.py',r'^Run\.(took|call_of|settle|_engine_answered|hook_delivered|hook_deliver|hook_reply)$',LO),
('browser-use','run.py',r'^Run\.(python|deliver)$',TO),('browser-use','run.py',r'^Run\.compacted$',CE),
('browser-use','run.py',r'^Replay\.judge$',SI),('browser-use','run.py',r'^Replay\.compact$',CS),
('browser-use','side.py',r'^(=SUMMARY_PROMPT|=CHECKPOINT|apply|engine_messages)$',CE),('browser-use','side.py',r'^(Trigger|cut_of)$',CS),
('browser-use','side.py',r'^(=JUDGE_PROMPT|=CACHED_ASK|=JUDGE_TOOL|_cut|trace|Result|cached_body|run_body|_judgement|cached_verdict|=MAX.*)$',SI),
('browser-use','tools.py',r'^(_float|to_json|args_as_dict|_one|_coerce|validate)$',TL),
('browser-use','wire.py',r'^parse_reply$',ST),
# chatdev
('chatdev','design.py',r'.*',GL),
('chatdev','graph.py',r'^(Expr|import)',GL),('chatdev','graph.py',r'.*',LO),
('chatdev','run.py',r'^Execution\.body$',W),('chatdev','run.py',r'^Execution\.(output|__init__)$',LO),('chatdev','run.py',r'^(parse_args)$',TO),
('chatdev','run.py',r'^reads$',RE),
('chatdev','tools.py',r'^raw_outcome$',RP),
('chatdev','wire.py',r'^deserialize$',ST),
# dr-tulu2
('dr-tulu2','run.py',r'^Budget',LO),('dr-tulu2','run.py',r'^python_json_error$',TL),('dr-tulu2','run.py',r'^Rollout\.(call|_check)$',LO),
('dr-tulu2','tools.py',r'^Transport',RT),('dr-tulu2','tools.py',r'.*(search|format|parse|asset|fetch|webterminal|terminal|Tools).*',TO),
('dr-tulu2','wire.py',r'^(Reply|parse|_text|_reasoning)$',ST),
# gpt-researcher
('gpt-researcher','gptr.py',r'^loads$',TL),('gpt-researcher','gptr.py',r'^(_split_with_regex|Splitter.*)$',TL),
('gpt-researcher','gptr.py',r'^(choose_agent|sub_queries)$',LO),
('gpt-researcher','gptr.py',r'^(retriever_results|pages|=_STOPWORDS|_stem|bm25_scores|lexical|research_context)$',TO),
('gpt-researcher','run.py',r'^Gptr\.(call|launch|research)$',LO),('gpt-researcher','run.py',r'^Gptr\.agent_answer$',LO),('gpt-researcher','run.py',r'^settings_problems$',RR),
('gpt-researcher','wire.py',r'^answer$',ST),('gpt-researcher','wire.py',r'^timed_out$',RT),
# little-coder
('little-coder','run.ts',r'^(adapterPrompt)$',LO),('little-coder','run.ts',r'^dockerExec$',LV),('little-coder','run.ts',r'^fileTree$',TO),
('little-coder','tools.ts',r'^writeVerdict$',TO),('little-coder','tools.ts',r'^(FileTree.*|parsePy.*|parseLiquid|parseTextToolCalls|parserFollowUp|ShellProxy\.finish)$',TO),
('little-coder','tools.ts',r'^(assess|correction)$',LO),
('little-coder','wire.ts',r'^(Answer|parseStream)$',ST),
# nod
('nod','run.ts',r'^modelLimits$',CS),('nod','run.ts',r'^cardAside$',TO),
# open-deep-research
('open-deep-research','run.py',r'^(settings|load_all)$',GLL),('open-deep-research','run.py',r'^Odr\.(call|launch|findings|brief_answer|structured|exit|conduct|compress)$',LO),
('open-deep-research','wire.py',r'^token_limit$',CS),
('open-deep-research','world.py',r'^(sse_messages|jsonrpc_answer)$',RP),('open-deep-research','world.py',r'^tool_result$',TO),
# pine
('pine','events.ts',r'^answersOf$',LO),('pine','events.ts',r'^(Obj|import)$',GL),('pine','events.ts',r'.*',LO),
('pine','run.ts',r'^(agentValues|noteTime)$',HE),('pine','run.ts',r'^wireConfig$',W),
('pine','wire.ts',r'^(parseDetail|parseStream|PineWire\.finishAssistant)$',ST),
# pr-agent
('pr-agent','prdiff.py',r'^(_guard_description|check_hunk_matches|extract_hunk_headers)$',TO),('pr-agent','prdiff.py',r'^review_notices$',TO),
('pr-agent','run.py',r'^(render|Pra)$',LO),('pr-agent','run.py',r'^command_values$',HE),
('pr-agent','wire.py',r'^(outcome|send)$',RT),
# prospero
('prospero','run.py',r'^Prospero\.(ended|before_request|stop|take_reply)$',LO),('prospero','run.py',r'^Bindings\.handle$',LO),
('prospero','run.py',r'^(_plain|_plain_args)$',RE),
('prospero','tools.py',r'^(_memory)$',TO),('prospero','tools.py',r'^(=STOP_PHRASES|_hasphrase|announces)$',LS),
('prospero','wire.py',r'^(Reply|parse|_first|PartCall)$',ST),
# stagehand
('stagehand','run.ts',r'^steps$',RP),('stagehand','run.ts',r'^normalise$',LO),
('stagehand','wire.ts',r'^(extractSchema)$',W),('stagehand','wire.ts',r'^(parse|readReply)$',LO),('stagehand','wire.ts',r'^diffCombinedTrees$',TO),
# storm
('storm','dsp_template.py',r'^(Expr|import)',GL),('storm','dsp_template.py',r'.*',TL),
('storm','run.py',r'^headers$',RP),('storm','run.py',r'^(Call\.call|Storm\.(predict|personas|expert|conversation|research|outline|section|article|polish))$',LO),
('storm','run.py',r'^(Call\.__init__|Call\.model|Storm\.__init__)$',GL),
('storm','storm_text.py',r'^(Expr|import)',GL),('storm','storm_text.py',r'.*',TO),
('storm','wire.py',r'^outcome$',RT),
# vanna
('vanna','run.py',r'^Session$',GL),
('vanna','tools.py',r'^(=MODELS|input_value|_check|validate)$',TL),('vanna','tools.py',r'^Memory$',TO),('vanna','tools.py',r'^Tools\.search$',TO),
('vanna','wire.py',r'^(Reply|parse_stream)$',ST),
# rd-agent (round S3)
('rd-agent','rd_loop.py',r'^EnvResult$',RP),('rd-agent','rd_loop.py',r'^(plain_sum|add)$',GL),
('rd-agent','rd_loop.py',r'^(Knowledge|KnowledgeBase|Queried|_cosine_similarity|Trace|Scheduler|Loop|Graph|Node)',LO),  # CoSTEER's knowledge base, the trace, the loop's stages
('rd-agent','rd_text.py',r'^(Expr|import)',GL),('rd-agent','rd_text.py',r'.*',LO),  # templates, reply parsing, the objects whose text goes into the prompts
('rd-agent','run.py',r'^Chat\._failed$',RT),('rd-agent','run.py',r'^(Chat|LLM)\.',W),('rd-agent','run.py',r'^distance$',LO),
('rd-agent','run.py',r'^(Logs|tasks_fallback)$',GL),
('rd-agent','wire.py',r'^(outcome|embedding_outcome)$',RT),('rd-agent','wire.py',r'^stream_reply$',ST),
# deerflow (round S3)
('deerflow','deerflow.py',r'^(Summarizer\.(should_summarize|_safe_cutoff_point|partition|_prefix_length))$',CS),
('deerflow','deerflow.py',r'^(Summarizer|count_tokens_approximately|buffer_string)',CE),
('deerflow','deerflow.py',r'^(OutputConfig|externalized_filename|budget_content|truncate_read_file_output|searxng_rows|safe_public_result_url|web_search_text)$',TO),
('deerflow','deerflow.py',r'^(Expr|import)',GL),('deerflow','deerflow.py',r'.*',LO),  # middlewares: untrusted-text framing, artifact registry, skill context
('deerflow','tool_output_synopsis.py',r'^(Expr|import)',GL),('deerflow','tool_output_synopsis.py',r'.*',TO),
('deerflow','run.py',r'^DeerFlow\.(call|model|context)$',LO),('deerflow','run.py',r'^DeerFlow\.tool_output$',TO),('deerflow','run.py',r'^search_path$',TO),
('deerflow','run.py',r'^DeerFlow\.ask_summary$',CE),('deerflow','run.py',r'^world_tools$',RP),
('deerflow','wire.py',r'^(Reply|parse|args_of|to_fausth)$',ST),
# dbgpt (round S3)
('dbgpt','run.py',r'^Agent\.(?!__init__)',LO),('dbgpt','run.py',r'^embeddings$',RP),
('dbgpt','tools.py',r'^(Step|parse_current_step|_parse_step|Memory)',LO),           # the ReAct step parser; the memory every request is rendered from
('dbgpt','tools.py',r'^(table_summary|summary_inputs|summary_pass)$',SI),          # datasource summaries for the embedding requests
('dbgpt','wire.py',r'^(Reply|parse_stream|to_fausth)$',ST),
]
