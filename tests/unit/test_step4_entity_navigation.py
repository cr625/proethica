"""Exercise the review page's navigation notices under rapid graph selection."""

from pathlib import Path
import shutil
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "app/static/js/scenario_pipeline/step4_review.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_replacing_entity_notice_before_fade_completes(tmp_path):
    harness = r"""
    const assert = require('node:assert/strict');
    let select, current = null;
    const container = {
        dataset: {},
        appendChild(el) { assert.equal(current, null); current = el; },
        querySelector() { return current; }
    };
    global.document = {
        addEventListener(name, handler) {
            if (name === 'entity-navigate') select = uri => handler({detail: {uri}});
        },
        getElementById() { return container; },
        querySelector(selector) {
            return selector.includes('.toast') ? current : {id: 'fullgraph'};
        },
        createElement() {
            return {setAttribute() {}, addEventListener() {}, remove() { current = null; }};
        }
    };
    global.window = {
        findEntityInTabs(uri) {
            return [{paneId: uri === 'only-here' ? 'fullgraph' : 'timeline'}];
        }
    };
    global.bootstrap = {Toast: class {
        constructor(el, options) { el.toast = this; this.options = options; }
        static getInstance(el) { return el.toast; }
        show() { this.pending = this.options.animation !== false; }
        dispose() { assert.ok(!this.pending, 'disposed during a fade'); }
    }};
    require(process.argv[2]);
    select('first');
    select('second');
    assert.match(current.innerHTML, /data-nav-uri="second"/);
    select('only-here');
    assert.equal(current, null);
    select('third');
    select(null);
    assert.equal(current, null);
    """
    test_file = tmp_path / "navigation.cjs"
    test_file.write_text(harness)
    subprocess.run([shutil.which("node"), str(test_file), str(SCRIPT)], check=True, timeout=10)
