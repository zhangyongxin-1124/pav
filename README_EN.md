# Product Auto Verify (pav)

> Give it a project path; get back an evidence-backed verification report, permission-tiered repairs, and a regression-verified closed loop.

A zero-dependency Python CLI (Python 3.8+) designed to be driven by an AI agent or run by hand in a terminal. Built for WeChat Mini Programs, web frontends and Python backends — the project type is auto-detected via `--profile`, and usable on any JS/TS/HTML/CSS/Python project tree.

## The problem it solves

"AI fixed the bugs" usually means "the tests turned green". Those are not the same thing. pav keeps the difference visible:

- every issue carries a stable code (`PAV-F-001` …), a severity, a permission tier, and evidence;
- every automated edit is backed up to a sandbox first and recorded in a fix log;
- after a repair, the tool re-scans and matches each vanished issue against an actual file change — **a disappeared issue without a corresponding edit is flagged as suspicious, not counted as fixed**;
- a file that shrinks by more than 30% during repair triggers a "green by deleting code" warning.

## Six-stage closed loop

| Stage | Command | Output |
|---|---|---|
| ① Sense | `pav sense` | Issue list (code / severity / tier / evidence) |
| ② Diagnose | `pav diagnose` | Clustered severity counts + health verdict |
| ③ Evaluate | `pav evaluate` | Strengths / weaknesses, each with evidence and impact |
| ④ Plan | `pav plan` | Actionable task list: basis, action, verification, rollback condition |
| ⑤ Fix | `pav fix` (preview) / `pav fix --auto` (apply) | No `--auto` = dry-run only; with `--auto` L0 auto-applied (sandboxed); L1 patches only; L2 plan only |
| ⑥ Verify | `pav verify` | Fix confirmation + suspicious list + file-shrink guard + provisional placeholders |
| ↩️ Rollback | `pav rollback --backup <ts>` | Restore sandbox backup and remove auto-created placeholders |

One command runs all six for up to 10 rounds:

```bash
python scripts/pav.py optimize --project /path/to/project
```

## Permission tiers (hard boundaries, enforced in code)

| Tier | Meaning | Automation policy |
|---|---|---|
| L0 | Low risk (console.log cleanup, clear API typo fix) | Sandbox backup → auto apply → regression verify → human review afterwards |
| L0m | Medium-risk whitelist (missing page/component placeholders, http→https) | Auto only with `--auto-level medium` (default for `optimize`), still sandboxed |
| L1 | Other medium risk (secret externalization, localhost config) | Unified diff written to `.pav/patches/`, human approval required |
| L2 | High risk (splitting 700-line files, refactors, UI interaction fixes) | Plan only, no code changes |
| L3 | Forbidden (test assertions, expectation changes, deleting cases, data model) | Refused. Human-authored only, with a requirement citation |

Additional limits: max **3** attempts per issue, then a handover report stating what was tried and where it stalled. Full run artifacts land in `<project>/.pav/` (sense, diagnose, evaluate, plan, fix log, backups, patches, reports, per-round quality score history).

## What it scans

- **Functional**: dead navigation targets, pages declared but missing, components referenced but missing, `bindtap` handlers that don't exist, `wx.*` API typos.
- **UI completeness**: broken image paths, `<image>` without `src`, `showLoading` without `hideLoading`, `wx.request` without failure callback, empty page styles, white-screen pages, runaway `!important`.
- **Security and portability**: hardcoded secrets, plain `http://` endpoints, hardcoded localhost addresses (a local pass is not a production pass).
- **Maintainability**: oversized files and high-complexity functions (change hotspots), cross-file duplication, loose equality.
- **Ecosystem (v1.2.0, loaded by `--profile`)**: broken local-resource links in web frontends (`PAV-W-001`), `print()` debug leftovers (`PAV-P-001`) and bare `except:` (`PAV-P-002`) in Python backends.

## Ecosystem profiles, ignore markers, and exclusions (v1.2.0)

pav no longer treats every project as a mini program. `--profile auto` (the default) detects the project type and loads only the relevant scanners:

```bash
python scripts/pav.py sense --project /path/to/app --profile web-frontend
python scripts/pav.py sense --project /path/to/app --profile python-backend
python scripts/pav.py sense --project /path/to/app --profile all
```

Supported profiles: `auto` · `wechat-miniprogram` · `web-frontend` · `python-backend` · `all`.

Two escape hatches reduce false positives: append `// pav:ignore` (or `# pav:ignore` / `pav:disable` / `pav:skip`) to a line to suppress its scan hit, or pass `--exclude <dir>` (repeatable) to skip whole directories such as test fixtures or vendored code.

## Encoding, filtering, and honest fixes (v1.1.2)

Source files are read as `utf-8-sig → utf-8 → gbk → utf-16`. The BOM-first order matters: a BOM file also decodes "successfully" as plain `utf-8`, leaving `\ufeff` in the string and making `json.loads` fail — which produced false red lines in earlier versions. Any leftover BOM is stripped, and JSON parse failures caused by a BOM are retried once before being reported.

Temporary and tooling artifacts (`~$*`, `*.tmp`, `*.bak`, `*.swp`, `desktop.ini`, `thumbs.db`, `.ds_store`) and directories such as `node_modules`, `dist`, `__pycache__`, `__MACOSX` never enter the quality gate. Noise is not a finding.

**Placeholder auto-fills are provisional, not fixes.** When pav creates a missing page/component, the empty shell is recorded as `provisional` — it is deliberately excluded from confirmed fixes and from the "functional completeness" count, and flagged as "awaiting replacement". Only real implementation, written by a human, turns it into a verified fix. This is the "green ≠ correct" boundary applied to auto-fill. `fix` is dry-run unless `--auto` is passed explicitly, and `pav rollback` restores any sandbox backup in one command.

## Quick start

```bash
git clone https://github.com/zhangyongxin-1124/pav.git
python pav/scripts/pav.py optimize --project D:/my-miniprogram

# or stage by stage
python pav/scripts/pav.py sense --project D:/my-miniprogram
python pav/scripts/pav.py sense --project D:/my-webapp --profile web-frontend
python pav/scripts/pav.py plan  --project D:/my-miniprogram --out 改进优化方案.md
python pav/scripts/pav.py verify --project D:/my-miniprogram
```

Self-test (builds a throwaway fixture with 10 known defect classes, repairs them, and asserts the guards hold):

```bash
python pav/scripts/pav.py selftest
```

## Honest limitations

1. **Static analysis is not runtime testing.** Interaction flows, network failures, and device-specific rendering still need manual or device testing.
2. **Rules are heuristic.** A typo suggestion is an approximation, not a compiler: L0 typo fixes require a similarity threshold and are still meant to be reviewed.
3. **The tool never claims success on unverifiable changes.** If the evidence isn't there, the issue stays open.

## Changelog

- **v1.2.0** — Ecosystem expansion + safer repairs + modularization: `--profile` profiles (wechat-miniprogram / web-frontend / python-backend / auto), new `PAV-W-001` / `PAV-P-001` / `PAV-P-002` scanners, evaluate history signals (recurring issues / success rate / escaped issues), inline `pav:ignore` + `--exclude`, line-precise `fix_typo` and http→https HEAD-probe downgrade, 1647-line monolith split into 11 modules.
- **v1.1.2** — CI exit-code contract fixed (all subcommands exit 0), `sense --json` emits machine-readable JSON, placeholder auto-fills marked `provisional` (excluded from confirmed fixes), `fix` is dry-run without `--auto`, new `rollback` command, attempt keys aligned with verify, OSS-term purification and executable doc contract tests.
- **v1.1.1** — False-red-line cleanup (BOM-first decoding, temp/lock file filtering, `ctx["errors"]` unpack fix).
- **v1.1.0** — 10-round deep optimization, UI completeness checks, medium-risk whitelist.
- **v1.0.0** — Six-stage closed loop, 28 static checks, L0–L3 tiers, sandbox backup, evidence matching.

## License

MIT © 张勇鑫 (Yongxin Zhang)
