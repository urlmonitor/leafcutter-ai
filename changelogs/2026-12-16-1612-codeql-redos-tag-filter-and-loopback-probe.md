---
title: "Four CodeQL alerts fixed: a debug-script regex that could hang, a false HTML-filter match, and a port probe on every interface"
date: "2026-12-16"
time: "16:12"
type: manual
components:
  - commit_guardian
  - security_scanner
  - testing_quality
summary: "Fixes the four CodeQL code-scanning alerts a consumer repository reports against deployed leafcutter files. check_debug_scripts.py: the module-docstring regex in parse_python_tags (two alerts, py/redos) let a comment line's '.' cross newlines under re.DOTALL, so a run of comment lines with no closing docstring backtracked exponentially; the prefix is now (?:#[^\\n]*\\n|\\s)*, which has one way to match any input. check_mermaid_complexity.py (py/bad-tag-filter): the flowchart edge regex contained '-->', which CodeQL reads as an HTML comment filter; edges are now found by plain substring tests that count exactly the same lines. port_registry.py (py/bind-socket-all-network-interfaces): the free-port probe bound '' (every interface) and now binds 127.0.0.1, where the live surface tester reaches the dev server."
description: "templates/scripts/commit_guardian/check_debug_scripts.py: parse_python_tags uses two precompiled patterns built from _PY_DOCSTRING_PREFIX = ^(?:#[^\\n]*\\n|\\s)*, replacing ^(?:#!/.*\\n)?(?:#.*\\n)*\\s* under re.DOTALL. Behaviour is unchanged for a module docstring preceded by a shebang, an encoding line, comment lines and blank lines. It is tighter in one case: after a leading comment the old prefix reached past code to any later docstring (a function's, say) and read tags from it; that no longer happens. templates/scripts/commit_guardian/check_mermaid_complexity.py: FLOWCHART_EDGE_PATTERN (regex) is replaced by FLOWCHART_EDGE_TOKENS ('-->', '---', '-.->', '==>') and is_flowchart_edge(line), an any(token in line) test kept out of count_elements so that function's complexity does not grow. scripts/port_registry.py: _probe_port_free binds (_PROBE_HOST, port) with _PROBE_HOST = '127.0.0.1'. A listener on all interfaces still occupies 127.0.0.1, so it is still reported busy. Tests: tests/test_check_debug_scripts_python_tags.py (new; three pathological inputs of 5000 comment lines run in a child process under a 20 s timeout, which the old regex exceeded; six behaviour tests); tests/test_check_mermaid_complexity.py (two edge-count tests, one comparing against the former regex over 18 sample lines); tests/test_port_registry_probe_host.py (new, kept apart from tests/test_port_registry.py, which is at the file-size limit; the probe binds 127.0.0.1; a real loopback listener makes the probe report the port busy)."
commits:
breaking: false
---

## Entry

The check that looks for tags in debug scripts could hang on an unusual file: a long run of
comment lines followed by a docstring that never closes made it work for minutes or longer.
It now finishes straight away on any input. It reads only the docstring at the top of the
script, which is where the tags belong; before, it could also pick up tags from a docstring
further down after code.

The mermaid diagram check counts the same arrows as before. It no longer uses a pattern
that security scanning mistook for an HTML comment filter.

When the live surface tester looks for a free port for a dev server, it now checks only on
this machine's own loopback address, where the dev server is reached. It no longer opens
the port on every network interface, even briefly.
