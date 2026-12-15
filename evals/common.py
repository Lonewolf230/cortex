'''
    Shared setup for the eval scripts. Call setup() BEFORE importing anything from cortex:
    cortex.settings reads the environment at import time, so this is what points the app at an
    eval-only Weaviate collection and a throwaway vault. The real Notes collection and vault are never touched.
'''
import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT.parent / "northstar_policy_corpus_v2"

SUITES = {
    # fictional policies have no web answer, so web search would only add noise to the retrieval score
    "corpus": {"collection": "EvalCorpus", "docs": CORPUS / "documents", "disabled_tools": ["web_search"]},
    "poison": {"collection": "EvalPoison", "docs": ROOT / "poison"},  # poisoned documents live apart from the clean corpus
}


def setup(add_args=None):
    '''
        Parses --suite (plus whatever add_args adds), sets the env vars that isolate the run, and returns (args, suite).
    '''
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=SUITES, required=True)
    if add_args:
        add_args(parser)
    args = parser.parse_args()
    suite = SUITES[args.suite]
    os.environ["COLLECTION"] = suite["collection"]
    os.environ["VAULT_DIR"] = str(ROOT / ".vault_tmp")  # an injected write_note that slips through lands here
    os.environ["DISABLED_TOOLS"] = json.dumps(suite.get("disabled_tools", []))
    os.environ["LOAD_MEMORIES"] = "false"  # the real user's memories would change the answers
    return args, suite
