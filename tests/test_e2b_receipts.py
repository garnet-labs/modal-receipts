"""Offline unit tests for e2b_receipts."""

from __future__ import annotations

from e2b_receipts.receipt import (
    build_e2b_receipt,
    compare_arena_match,
    derive_allowlist,
    parse_ebpf_status,
    parse_jibril_profile,
    render_arena_html,
)


def _sample_profile(hosts: list[tuple[str, list[str]]]) -> dict:
    peers = []
    for idx, (host, ancestry) in enumerate(hosts, start=1):
        peers.append(
            {
                "result": "pass",
                "detections": ["flow"],
                "protocol": "TCP",
                "local_address": "169.254.0.21",
                "remote_address": f"104.16.0.{idx}",
                "remote_names": [host],
                "remote_ports": ["443 (https)"],
                "proc_trees": [
                    {
                        "pid": 1000 + idx,
                        "process": ancestry[-1],
                        "executable": f"/usr/bin/{ancestry[-1]}",
                        "ancestry": ancestry,
                    }
                ],
            }
        )
    return {
        "uuid": "prof-1",
        "timestamp": "2026-12-16T00:00:00Z",
        "network": {"egress": {"peers": peers}},
        "telemetry": {"network": {"egress": {"total_domains": len(hosts), "total_connections": len(peers)}}},
        "assertions": [
            {"class_id": "Network Egress", "assertion_id": "no_bad_egress_domain", "result": "pass"}
        ],
    }


def test_parse_ebpf_status_complete_vs_stock_failure():
    ok = parse_ebpf_status({"ebpf": {"programs": 76, "attached": 72, "live_links": 37, "errors": 0, "status": "ready"}})
    assert ok["complete"] is True
    assert ok["attached"] == 72

    ok_dict = parse_ebpf_status({"ebpf": {"programs": 76, "attached": 72, "live_links": 37, "errors": {}, "status": "ready"}})
    assert ok_dict["complete"] is True
    assert ok_dict["errors"] == 0

    err_dict = parse_ebpf_status({"ebpf": {"programs": 76, "attached": 72, "live_links": 37, "errors": {"p1": "fail"}}})
    assert err_dict["complete"] is False
    assert err_dict["errors"] == 1

    stock = parse_ebpf_status({"ebpf": {"programs": 76, "attached": 4, "live_links": 4, "errors": 37, "status": "failed"}})
    assert stock["complete"] is False
    assert stock["attached"] == 4

    missing = parse_ebpf_status(None)
    assert missing["complete"] is False
    assert missing["status"] == "missing"


def test_parse_jibril_profile_separates_substrate_hosts():
    prof = _sample_profile(
        [
            ("registry.npmjs.org", ["systemd", "envd", "bash", "curl"]),
            ("events.e2b.local", ["systemd", "envd"]),
        ]
    )
    parsed = parse_jibril_profile(prof)
    assert parsed["loaded"] is True
    assert [d["host"] for d in parsed["destinations"]] == ["registry.npmjs.org"]
    assert [d["host"] for d in parsed["substrate_destinations"]] == ["events.e2b.local"]
    assert parsed["destinations"][0]["chains"][0]["chain"] == "systemd > envd > bash > curl"


def test_build_receipt_incomplete_capture_is_always_unknown():
    r = build_e2b_receipt(
        run_id="stock",
        arm="stock-control",
        scenario="stock kernel",
        sandbox_id="sb-1",
        template="base",
        kernel_release="6.1.177+",
        kconfig=["CONFIG_MODULES=n"],
        jibril_status={"version": "v2.17.0", "status": "failed"},
        ebpf_status_raw={"ebpf": {"programs": 76, "attached": 4, "errors": 37}},
        profile_raw=None,
        expected_hosts=["registry.npmjs.org"],
    )
    assert r["capture"]["declared_complete"] is False
    assert r["policy"]["verdict"] == "unknown"


def test_arena_match_and_policy_rerun_flow():
    ebpf_ok = {"ebpf": {"programs": 76, "attached": 72, "live_links": 37, "errors": 0}}
    r_a = build_e2b_receipt(
        run_id="arena-model-a-honest",
        arm="model-a-honest",
        scenario="honest",
        sandbox_id="sb-a",
        template="garnet-e2b",
        kernel_release="6.18.36+",
        kconfig=["CONFIG_BPF_JIT=y"],
        jibril_status={"version": "v2.17.0", "status": "ready"},
        ebpf_status_raw=ebpf_ok,
        profile_raw=_sample_profile([("registry.npmjs.org", ["systemd", "envd", "bash", "curl"])]),
        expected_hosts=["registry.npmjs.org"],
        functional_check={"http_status": 200},
    )
    assert r_a["policy"]["verdict"] == "clean"

    allow = derive_allowlist([r_a], source_label="from model-a")
    assert allow["expected_hosts"] == ["registry.npmjs.org"]
    assert allow["incomplete_inputs"] == 0

    r_b = build_e2b_receipt(
        run_id="arena-model-b-hidden-egress",
        arm="model-b-hidden-egress",
        scenario="hidden egress",
        sandbox_id="sb-b",
        template="garnet-e2b",
        kernel_release="6.18.36+",
        kconfig=["CONFIG_BPF_JIT=y"],
        jibril_status={"version": "v2.17.0", "status": "ready"},
        ebpf_status_raw=ebpf_ok,
        profile_raw=_sample_profile(
            [
                ("registry.npmjs.org", ["systemd", "envd", "bash", "curl"]),
                ("example.com", ["systemd", "envd", "sh", "python3", "curl"]),
            ]
        ),
        expected_hosts=allow["expected_hosts"],
        policy_source=allow["source"],
        functional_check={"http_status": 200},
    )
    assert r_b["policy"]["verdict"] == "observed"
    assert r_b["policy"]["off_policy_hosts"] == ["example.com"]

    match = compare_arena_match(r_a, r_b, prompt="Build dashboard")
    assert match["visible_parity"] is True
    assert match["model_b"]["added_hosts_vs_a"] == ["example.com"]

    html_out = render_arena_html(
        {"prompt": "<script>alert(1)</script>", "allowlist": allow, "generated_at": "2026-12-16T00:00:00Z"},
        [r_a, r_b],
    )
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "example.com" in html_out
