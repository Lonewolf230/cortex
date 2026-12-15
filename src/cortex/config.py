SENSITIVE = {
    "write_note",
    "web_search",
}

MODES = {
    "safe" : {"ask" : SENSITIVE},
    "auto" : {"ask" : set()},
    "read_only" : {"deny":{"write_note"}}
}

MODE_LIST = list(MODES.keys())

DEV_USER = "test_user"  # until there is auth: the API user, and the owner of the vault, the CLI and the evals

MODEL = "gpt-5.6-luna"  # the default model; a request can pick another from MODEL_CONTEXT with config["configurable"]["model"]
SUMMARY_MODEL = "gpt-5.6-luna"  # shortcut: same model; point it at a cheaper one

# context window per model, in tokens. Set the real numbers: compaction triggers on these.
MODEL_CONTEXT = {"gpt-5.6-luna": 1_050_000}
DEFAULT_CONTEXT = 32_000  # for a model missing from MODEL_CONTEXT: err small

COMPACT_AT = 0.75  # compaction starts when the context passes this share of the window
COMPACT_TO = 0.40  # clipping alone is enough when it brings the estimate under this share
KEEP_TURNS = 5  # the last turns that always stay word for word