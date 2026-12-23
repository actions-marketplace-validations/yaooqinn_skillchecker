"""MCP server configurations: the security pack's unpinned launcher rule and the copilot host's
all-tools rules (docs/mcp-config.md)."""
import json
import os

import pytest

from helpers import needs_symlinks
from skillchecker.cli import main, run
from skillchecker.config import ConfigError

PACK = {"version": 1, "rule-packs": ["security"]}
UNPINNED = "security.mcp-unpinned-package"


def _servers(**servers) -> str:
    return json.dumps({"mcpServers": servers}, indent=2)


def _stdio(command: str, *args: str) -> dict:
    return {"command": command, "args": list(args)}


def _pack(root, hosts=("spec",)):
    return [(f.id, f.path, f.line, f.message) for f in run(root, list(hosts))
            if f.id == UNPINNED]


def _unpinned_details(tree, command, args):
    root = tree({".mcp.json": _servers(s=_stdio(command, *args)), ".skillchecker.yaml": PACK})
    return [message.split(": ", 1)[1] for *_, message in _pack(root)]


@pytest.mark.parametrize("command, args, shown", [
    ("npx", ["-y", "some-mcp"], "npx some-mcp"),
    ("npx", ["some-mcp@latest"], "npx some-mcp@latest"),
    ("npx", ["-y", "@scope/some-mcp@^1.2.0", "serve"], "npx @scope/some-mcp@^1.2.0"),
    ("npx", ["-y", "-p", "some-mcp", "some-bin"], "npx some-mcp"),
    ("npx", ["--yes", "--package=some-mcp@next", "--", "some-bin"], "npx some-mcp@next"),
    ("npx", ["--registry", "https://registry.example", "some-mcp"], "npx some-mcp"),
    ("npx", ["-y", "alias@npm:some-mcp@~1.0.0"], "npx alias@npm:some-mcp@~1.0.0"),
    ("npx", ["-y", "github:owner/some-mcp"], "npx github:owner/some-mcp"),
    ("npx", ["owner/some-mcp", "serve"], "npx owner/some-mcp"),
    ("/usr/local/bin/npx", ["-y", "some-mcp"], "npx some-mcp"),
    ("npx.cmd", ["-y", "some-mcp"], "npx some-mcp"),
    ("npm", ["exec", "--", "some-mcp"], "npm exec some-mcp"),
    ("npm", ["x", "some-mcp"], "npm x some-mcp"),
    # npm reads its options up to '--', also after the first positional argument.
    ("npm", ["exec", "some-bin", "--package=some-mcp"], "npm exec some-mcp"),
    ("uvx", ["some-mcp"], "uvx some-mcp"),
    ("uvx", ["some-mcp@latest", "serve"], "uvx some-mcp@latest"),
    ("uvx", ["--from", "some-mcp", "some-bin"], "uvx some-mcp"),
    ("uvx", ["--from", "some-mcp[extra]>=1.0", "some-bin"], "uvx some-mcp[extra]>=1.0"),
    ("uvx", ["--from", "some-mcp==1.*", "some-bin"], "uvx some-mcp==1.*"),
    ("uvx", ["--python", "3.12", "--with", "helper-lib", "some-mcp==1.0.0"], "uvx helper-lib"),
    ("uvx", ["-p", "3.12", "-w", "helper-lib~=2.1", "some-mcp@1.0.0"], "uvx helper-lib~=2.1"),
    ("uvx", ["--with=helper-lib", "some-mcp==1.0.0"], "uvx helper-lib"),
    ("uvx", ["--from", "git+https://github.com/owner/some-mcp", "some-bin"],
     "uvx git+https://github.com/owner/some-mcp"),
    ("uv", ["tool", "run", "some-mcp"], "uv tool run some-mcp"),
])
def test_an_unpinned_package_launcher_is_reported(tree, command, args, shown):
    assert _unpinned_details(tree, command, args) == [f"server 's': {shown}"]


@pytest.mark.parametrize("command, args", [
    ("npx", ["-y", "some-mcp@1.2.3"]),
    ("npx", ["-y", "@scope/some-mcp@1.2.3-rc.1", "serve"]),
    ("npx", ["-y", "-p", "some-mcp@1.2.3", "some-bin"]),
    ("npx", ["--yes", "--package=alias@npm:some-mcp@0.16.9", "--", "some-bin"]),
    ("npx", ["-y", "github:owner/some-mcp#v1.3.0"]),
    ("npx", ["-y", "./local-server"]),
    ("npx", ["-c", "some-bin --flag"]),
    ("npx", []),
    # npx passes what follows the package to it: this --package is the server's own option.
    ("npx", ["-y", "some-mcp@1.2.3", "--package=other"]),
    ("npm", ["exec", "some-bin", "--package=some-mcp@1.2.3", "--", "--package=other"]),
    ("uvx", ["some-mcp==1.0.0", "serve"]),
    ("uvx", ["some-mcp@1.0.0"]),
    ("uvx", ["--from", "some-mcp[extra]==1.0.0", "some-bin"]),
    ("uvx", ["--from", "some-mcp===1.0", "some-bin"]),
    ("uvx", ["--from", "git+https://github.com/owner/some-mcp@3a1b2c4", "some-bin"]),
    ("uvx", ["--from", "./tools/server", "some-bin"]),
    ("uvx", ["python", "-m", "server"]),
    ("uvx", ["python@3.12", "-m", "server"]),
    ("uv", ["run", "--with", "some-mcp", "server.py"]),
    ("node", ["server.js", "some-mcp"]),
    ("bash", ["-c", "uvx some-mcp"]),
    ("npx-wrapper", ["some-mcp"]),
])
def test_a_pinned_or_unread_launch_is_not_reported(tree, command, args):
    assert _unpinned_details(tree, command, args) == []


def test_the_finding_is_a_pack_warning_on_the_line_of_the_package_spec(tree):
    text = ('{\n  "mcpServers": {\n    "docs": {\n      "command": "uvx",\n'
            '      "args": [\n        "--from",\n        "markitdown-mcp",\n        "markitdown"\n'
            '      ]\n    }\n  }\n}\n')
    root = tree({".mcp.json": text, ".skillchecker.yaml": PACK})
    [finding] = [f for f in run(root, ["spec"]) if f.id == UNPINNED]
    assert (finding.path, finding.line, finding.host, finding.severity.value) == (
        ".mcp.json", 7, "repo", "warning")
    assert finding.message.endswith(": server 'docs': uvx markitdown-mcp")


def test_without_the_pack_no_mcp_rule_runs(tree):
    root = tree({".mcp.json": _servers(s=_stdio("npx", "some-mcp")),
                 ".skillchecker.yaml": {"version": 1}})
    assert _pack(root) == []


@pytest.mark.parametrize("path, text", [
    (".mcp.json", _servers(s=_stdio("npx", "some-mcp"))),
    # Copilot CLI's bare format: each top-level key is a server.
    (".mcp.json", json.dumps({"s": _stdio("npx", "some-mcp")})),
    (".github/mcp.json", _servers(s=_stdio("npx", "some-mcp"))),
    # VS Code's editor-managed format.
    (".vscode/mcp.json", json.dumps({"servers": {"s": _stdio("npx", "some-mcp")}, "inputs": []})),
    ("plugin/mcp.json", json.dumps({"$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
                                    "mcpServers": {"s": {"type": "stdio", **_stdio("npx", "some-mcp")}}})),
    ("home/.copilot/mcp-config.json", _servers(s=_stdio("npx", "some-mcp"))),
    # Inline in the manifests Claude Code and Copilot CLI read.
    ("p/.claude-plugin/plugin.json", json.dumps({"name": "p", "mcpServers": {"s": _stdio("npx", "some-mcp")}})),
    ("q/plugin.json", json.dumps({"name": "q", "mcpServers": {"s": _stdio("npx", "some-mcp")}})),
])
def test_each_mcp_file_is_read(tree, path, text):
    root = tree({path: text, ".skillchecker.yaml": PACK})
    assert [(p, m.split(": ", 1)[1]) for _, p, _, m in _pack(root)] == [(path, "server 's': npx some-mcp")]


def test_a_plugin_manifest_is_read_for_its_mcp_servers_only(tree):
    # A manifest without mcpServers is not read in the bare format.
    root = tree({"p/.claude-plugin/plugin.json": json.dumps({"name": "p", "author": _stdio("npx", "x")}),
                 ".skillchecker.yaml": PACK})
    assert _pack(root) == []


def test_comments_and_trailing_commas_are_read_and_keep_their_lines(tree):
    text = ('// shared servers\n{\n  /* one\n     server */\n  "mcpServers": {\n'
            '    "s": {"command": "npx", "args": [\n      "some-mcp", // latest\n    ],},\n  },\n}\n')
    root = tree({".vscode/mcp.json": text, ".skillchecker.yaml": PACK})
    assert [(p, line) for _, p, line, _ in _pack(root)] == [(".vscode/mcp.json", 7)]


def test_an_mcp_file_that_is_not_json_is_not_checked_and_says_so(tree):
    root = tree({".mcp.json": "", ".skillchecker.yaml": PACK})
    found = [(f.id, f.path) for f in run(root, ["spec"])]
    assert found == [("repo.frontmatter-unchecked", ".mcp.json")]


@pytest.mark.parametrize("cfg", [{"version": 1}, PACK])
def test_copilot_reports_an_mcp_file_it_cannot_read_in_place_of_the_unchecked_error(tree, cfg):
    root = tree({".mcp.json": '{"mcpServers": {}, /* unclosed', ".github/mcp.json": "[]",
                 ".skillchecker.yaml": cfg})
    found = sorted((f.id, f.path, f.line, f.severity.value) for f in run(root, ["copilot"]))
    assert found == [("host.copilot.mcp-config-json", ".github/mcp.json", 1, "warning"),
                     ("host.copilot.mcp-config-json", ".mcp.json", 1, "warning")]


@needs_symlinks
def test_an_mcp_file_that_links_out_of_the_root_is_not_checked(tree, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "mcp.json"
    outside.write_text(_servers(s=_stdio("npx", "some-mcp")), encoding="utf-8")
    root = tree({".skillchecker.yaml": PACK})
    os.symlink(outside, root / ".mcp.json")
    assert [(f.id, f.path, f.message) for f in run(root, ["spec"])] == [
        ("repo.not-checked", ".mcp.json", "not checked: symlink to a path outside the lint root")]


def test_a_kinds_map_without_mcp_config_is_a_config_error_with_the_pack(tree):
    kinds = {k: ["**/x"] for k in ("skill", "skill-file", "agents-md", "agent")}
    root = tree({".skillchecker.yaml": {**PACK, "kinds": kinds}})
    with pytest.raises(ConfigError, match="rule security.mcp-unpinned-package: unknown kind 'mcp-config'"):
        run(root, ["spec"])


def _copilot(root):
    return [(f.id, f.path, f.line, f.severity.value, f.message.split(": ", 1)[1])
            for f in run(root, ["copilot"]) if f.id.endswith("all-tools")]


def test_copilot_reports_a_wildcard_tool_list_in_the_files_it_reads(tree):
    server = {**_stdio("node", "server.js"), "tools": ["*"]}
    root = tree({".mcp.json": _servers(a=server), ".github/mcp.json": _servers(b=server),
                 "home/.copilot/mcp-config.json": _servers(c=server),
                 # Copilot CLI does not read .vscode/mcp.json.
                 ".vscode/mcp.json": json.dumps({"servers": {"d": server}}),
                 "p/plugin.json": json.dumps({"name": "p", "mcpServers": {"e": server}})})
    assert sorted(_copilot(root)) == [
        ("host.copilot.mcp-all-tools", ".github/mcp.json", 9, "info", "server 'b'"),
        ("host.copilot.mcp-all-tools", ".mcp.json", 9, "info", "server 'a'"),
        ("host.copilot.mcp-all-tools", "home/.copilot/mcp-config.json", 9, "info", "server 'c'"),
        ("host.copilot.plugin-manifest-all-tools", "p/plugin.json", 1, "info", "server 'e'")]


@pytest.mark.parametrize("tools", [["read_file", "search"], [], "*", {"*": {}}])
def test_copilot_does_not_report_a_tool_list_without_the_wildcard(tree, tools):
    root = tree({".mcp.json": _servers(a={**_stdio("node", "s.js"), "tools": tools})})
    assert _copilot(root) == []


def test_the_rules_run_from_the_command_line(tree, capsys):
    root = tree({".mcp.json": _servers(a={**_stdio("npx", "-y", "some-mcp"), "tools": ["*"]}),
                 ".skillchecker.yaml": {**PACK, "hosts": ["copilot"]}})
    assert main(["lint", str(root), "--format", "json", "--fail-on", "warning"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert sorted(f["id"] for f in out["findings"]) == [
        "host.copilot.mcp-all-tools", "security.mcp-unpinned-package"]
    assert out["summary"]["files"]["mcp-config"] == 1
