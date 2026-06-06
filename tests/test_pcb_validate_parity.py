"""Tests for the new schematic-parity surfacing + footprint-field tooling.

Covers spec items 1-6:
- ``pcb validate`` surfaces KiCad ``schematic_parity`` findings (item 1-4).
- ``pcb sync`` propagates / adds custom BOM fields (item 5).
- ``pcb edit footprint set-property`` can ADD a missing property (item 6).
- ``mod edit set-property`` on a standalone ``.kicad_mod`` (item 7 / test 5-6).

kicad-cli-dependent tests are gated by :data:`needs_kicad_cli`; pure-Python
unit tests (parser / helper level) run unconditionally.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.conftest import needs_kicad_cli
from tests.helpers import run_cli

_SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "kicad-tool" / "scripts"


def _import_scripts():
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import pcb_edit  # noqa: WPS433
    import pcb_netlist  # noqa: WPS433

    return pcb_edit, pcb_netlist


# ---------------------------------------------------------------------------
# Test 1 — pcb validate surfaces schematic_parity (field mismatch) (items 1-4)
# ---------------------------------------------------------------------------
@needs_kicad_cli
def test_pcb_validate_schematic_parity_json(pcb_parity_fixture: Path) -> None:
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    drc_report = pcb_parity_fixture.parent / "drc.rpt"
    netlist_out = pcb_parity_fixture.parent / "sch-netlist.net"
    # A field mismatch makes validate exit nonzero, so check=False.
    out = run_cli(
        "pcb", "validate", str(pcb_parity_fixture), str(sch),
        "--drc-report", str(drc_report),
        "--netlist-out", str(netlist_out),
        check=False,
    )
    # Existing keys preserved.
    assert "drc" in out
    assert "netlist" in out
    assert "parity" in out
    # New top-level key is a list.
    assert "schematic_parity" in out
    assert isinstance(out["schematic_parity"], list)
    assert len(out["schematic_parity"]) > 0
    # The Manufacturer mismatch on R1 must appear with the normalized shape.
    mism = [
        f for f in out["schematic_parity"]
        if f.get("refdes") == "R1" and f.get("field") == "Manufacturer"
    ]
    assert mism, f"no R1 Manufacturer finding in {out['schematic_parity']}"
    f = mism[0]
    assert f["type"] == "footprint_symbol_field_mismatch"
    assert f["kind"] == "field_mismatch"
    assert f["pcb_value"] == "WRONGMFR"
    assert f["schematic_value"] == "Murata"
    # A net_conflict entry (item desc "Pad 1 [NET1] of R1 on F.Cu") normalizes
    # to kind="other" and is still surfaced (not dropped), with no misleading
    # refdes harvested from the non-"Footprint " item description.
    others = [f for f in out["schematic_parity"] if f.get("kind") == "other"]
    assert others, f"no kind=other (net_conflict) finding in {out['schematic_parity']}"
    assert others[0]["refdes"] is None


_MANUFACTURER_PROP_BLOCK = (
    '\t\t(property "Manufacturer" "WRONGMFR"\n'
    '\t\t\t(at 0 0 0)\n'
    '\t\t\t(unlocked yes)\n'
    '\t\t\t(layer "F.Fab")\n'
    '\t\t\t(hide yes)\n'
    '\t\t\t(uuid "00000000-0000-0000-0000-00000000aa06")\n'
    '\t\t\t(effects\n'
    '\t\t\t\t(font\n'
    '\t\t\t\t\t(size 1 1)\n'
    '\t\t\t\t\t(thickness 0.15)\n'
    '\t\t\t\t)\n'
    '\t\t\t)\n'
    '\t\t)\n'
)


@needs_kicad_cli
def test_pcb_validate_schematic_parity_missing_field(pcb_parity_fixture: Path) -> None:
    """When the symbol has a field the footprint lacks, KiCad emits "Missing
    symbol field 'X' in footprint", which must normalize to kind="missing_field".

    The R1 symbol carries ``Manufacturer``; remove R1's footprint Manufacturer
    property entirely so the symbol-has / footprint-lacks case holds."""
    pcb = pcb_parity_fixture
    text = pcb.read_text()
    assert _MANUFACTURER_PROP_BLOCK in text, "fixture shape changed"
    pcb.write_text(text.replace(_MANUFACTURER_PROP_BLOCK, "", 1))

    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    out = run_cli(
        "pcb", "validate", str(pcb), str(sch),
        "--drc-report", str(pcb_parity_fixture.parent / "drc.rpt"),
        "--netlist-out", str(pcb_parity_fixture.parent / "n.net"),
        check=False,
    )
    missing = [
        f for f in out["schematic_parity"]
        if f.get("kind") == "missing_field" and f.get("field") == "Manufacturer"
    ]
    assert missing, f"no missing_field finding in {out['schematic_parity']}"
    assert missing[0]["refdes"] == "R1"


@needs_kicad_cli
def test_pcb_validate_schematic_parity_exit_nonzero(pcb_parity_fixture: Path) -> None:
    """A field mismatch must make ``pcb validate`` exit nonzero (item 3)."""
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    argv = [
        sys.executable, "-m", "kicad_tool",
        "pcb", "validate", str(pcb_parity_fixture), str(sch),
        "--drc-report", str(pcb_parity_fixture.parent / "drc.rpt"),
        "--netlist-out", str(pcb_parity_fixture.parent / "n.net"),
        "--format", "json",
    ]
    import subprocess

    proc = subprocess.run(argv, capture_output=True, text=True)
    assert proc.returncode != 0


@needs_kicad_cli
def test_pcb_validate_schematic_parity_text(pcb_parity_fixture: Path) -> None:
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    out = run_cli(
        "pcb", "validate", str(pcb_parity_fixture), str(sch),
        "--drc-report", str(pcb_parity_fixture.parent / "drc.rpt"),
        "--netlist-out", str(pcb_parity_fixture.parent / "n.net"),
        format="text",
        check=False,
    )
    assert "Schematic parity" in out
    # The Manufacturer mismatch must surface in text output.
    assert "Manufacturer" in out


# ---------------------------------------------------------------------------
# Test 2 — no new validate flag is required / a bogus flag errors
# ---------------------------------------------------------------------------
@needs_kicad_cli
def test_pcb_validate_no_extra_flag_needed(pcb_parity_fixture: Path) -> None:
    """Plain ``<board> <sch>`` works (no schematic-parity flag required)."""
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    out = run_cli(
        "pcb", "validate", str(pcb_parity_fixture), str(sch),
        check=False,
    )
    assert "schematic_parity" in out


def test_pcb_validate_bogus_parity_flag_errors(pcb_parity_fixture: Path) -> None:
    """A made-up parity flag is rejected by argparse (nonzero exit)."""
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    with pytest.raises(RuntimeError):
        run_cli(
            "pcb", "validate", str(pcb_parity_fixture), str(sch),
            "--schematic-parity",
            check=True,
        )


# ---------------------------------------------------------------------------
# Test 3 — pcb sync adds/keeps custom BOM fields
# ---------------------------------------------------------------------------
def test_parse_components_harvests_custom_fields(tmp_path: Path) -> None:
    """``parse_components`` collects custom user fields into ``fields`` and
    excludes structural / ki_* / dedicated-slot names."""
    _pcb_edit, pcb_netlist = _import_scripts()
    netlist = tmp_path / "n.net"
    netlist.write_text(
        """(export (version "E")
  (components
    (comp (ref "R1")
      (value "10k")
      (footprint "Resistor_SMD:R_0603_1608Metric")
      (datasheet "~")
      (property (name "Manufacturer") (value "Murata"))
      (property (name "MPN") (value "ABC123"))
      (property (name "LCSC") (value "C194427"))
      (property (name "Description") (value "should be excluded"))
      (property (name "Footprint") (value "should be excluded"))
      (property (name "Sheetfile") (value "minimal.kicad_sch"))
      (property (name "ki_keywords") (value "R res"))
      (property (name "dnp"))
    )
  )
)
""",
        encoding="utf-8",
    )
    comps = pcb_netlist.parse_components(netlist)
    fields = comps["R1"]["fields"]
    assert fields == {"Manufacturer": "Murata", "MPN": "ABC123", "LCSC": "C194427"}


def test_set_or_add_fp_property_adds_when_absent() -> None:
    """``_set_or_add_fp_property`` inserts a missing BOM property; round-trips."""
    pcb_edit, _ = _import_scripts()
    fp_block = (
        '\t(footprint "Lib:R"\n'
        '\t\t(layer "F.Cu")\n'
        '\t\t(property "Reference" "R1"\n'
        '\t\t\t(uuid "00000000-0000-0000-0000-0000000000a1")\n'
        '\t\t)\n'
        '\t\t(property "Value" "10k"\n'
        '\t\t\t(uuid "00000000-0000-0000-0000-0000000000a2")\n'
        '\t\t)\n'
        '\t\t(attr smd)\n'
        '\t)'
    )
    new_block, old, action = pcb_edit._set_or_add_fp_property(
        fp_block, "Manufacturer", "Murata"
    )
    assert action == "added"
    assert old is None
    assert '(property "Manufacturer" "Murata"' in new_block
    # Inserted after the last existing property, before (attr smd).
    assert new_block.index("Manufacturer") < new_block.index("(attr smd)")
    assert new_block.index("Manufacturer") > new_block.index('"Value"')
    # Re-running with the same value is now a no-op (rewrite/unchanged path).
    again, old2, action2 = pcb_edit._set_or_add_fp_property(
        new_block, "Manufacturer", "Murata"
    )
    assert action2 == "unchanged"
    assert old2 == "Murata"
    assert again == new_block


@needs_kicad_cli
def test_pcb_sync_adds_missing_bom_field(pcb_parity_fixture: Path) -> None:
    """End-to-end: the symbol carries MPN that the R1 footprint lacks; after
    sync the footprint gains it (reported via ``property_added``)."""
    pcb_edit, _ = _import_scripts()
    sch = pcb_parity_fixture.parent / "minimal_parity.kicad_sch"
    netlist = pcb_parity_fixture.parent / "sch-netlist.net"
    # Export a real netlist from the schematic via the CLI.
    run_cli("sch", "netlist", str(sch), "-o", str(netlist), format="text")
    res = pcb_edit.sync_from_schematic(
        pcb_parity_fixture, netlist, dry_run=True
    )
    added = res["details"]["property_added"]
    # R1 lacks MPN on the board; it must be queued for addition.
    assert any(
        e["ref"] == "R1" and e["name"] == "MPN" for e in added
    ), f"MPN not added: {added}"


# ---------------------------------------------------------------------------
# Test 4 — pcb edit footprint set-property can ADD a missing property
# ---------------------------------------------------------------------------
def test_pcb_edit_footprint_set_property_adds_missing(pcb_fixture: Path) -> None:
    out = run_cli(
        "pcb", "edit", "footprint", "set-property",
        str(pcb_fixture), "R1", "Manufacturer", "Murata",
        "--dry-run",
    )
    assert out["action"] == "set_footprint_property"
    assert out["details"]["ref"] == "R1"
    assert out["details"]["key"] == "Manufacturer"
    assert out["details"]["new"] == "Murata"
    assert out["details"]["created"] is True
    assert out["details"]["old"] is None
    assert '(property "Manufacturer" "Murata"' in out["diff"]


def test_pcb_edit_footprint_set_property_rewrite_existing(pcb_fixture: Path) -> None:
    """Rewriting an existing property still works; created is False."""
    out = run_cli(
        "pcb", "edit", "footprint", "set-property",
        str(pcb_fixture), "R1", "Value", "22k",
        "--dry-run",
    )
    assert out["details"]["new"] == "22k"
    assert out["details"]["old"] == "10k"
    assert out["details"]["created"] is False


def test_pcb_edit_footprint_set_property_reference_protected(pcb_fixture: Path) -> None:
    with pytest.raises(RuntimeError):
        run_cli(
            "pcb", "edit", "footprint", "set-property",
            str(pcb_fixture), "R1", "Reference", "R9",
            "--dry-run",
        )


# ---------------------------------------------------------------------------
# Test 5 — mod edit set-property on a standalone .kicad_mod
# ---------------------------------------------------------------------------
def test_mod_edit_set_property_adds_missing(mod_fixture: Path) -> None:
    out = run_cli(
        "mod", "edit", "set-property",
        str(mod_fixture), "Manufacturer", "Murata",
        "--dry-run",
    )
    assert out["action"] == "set_mod_property"
    assert out["details"]["key"] == "Manufacturer"
    assert out["details"]["new"] == "Murata"
    assert out["details"]["created"] is True
    assert out["details"]["old"] is None
    assert '(property "Manufacturer" "Murata"' in out["diff"]


def test_mod_edit_set_property_rewrite_existing(mod_fixture: Path) -> None:
    out = run_cli(
        "mod", "edit", "set-property",
        str(mod_fixture), "Value", "R_new",
        "--dry-run",
    )
    assert out["details"]["new"] == "R_new"
    assert out["details"]["old"] == "R_test"
    assert out["details"]["created"] is False


def test_mod_edit_set_property_reference_protected(mod_fixture: Path) -> None:
    with pytest.raises(RuntimeError):
        run_cli(
            "mod", "edit", "set-property",
            str(mod_fixture), "Reference", "X**",
            "--dry-run",
        )


def test_mod_edit_set_property_preserves_other_contents(mod_fixture: Path) -> None:
    """A real (non-dry-run) add preserves pads/uuids and only inserts the
    property."""
    before = mod_fixture.read_text(encoding="utf-8")
    run_cli(
        "mod", "edit", "set-property",
        str(mod_fixture), "Manufacturer", "Murata",
    )
    after = mod_fixture.read_text(encoding="utf-8")
    # Property added.
    assert '(property "Manufacturer" "Murata"' in after
    # Pads / their uuids preserved verbatim.
    assert "00000000-0000-0000-0000-00000000dd03" in after
    assert "00000000-0000-0000-0000-00000000dd04" in after
    assert '(pad "1" smd roundrect' in after
    # Pre-existing Value property untouched.
    assert '(property "Value" "R_test"' in after
    # Everything that was there before is still present (superset).
    for line in before.splitlines():
        s = line.strip()
        if s:
            assert s in after


# ---------------------------------------------------------------------------
# Test 6 — refresh-after-template-update: .kicad_mod retains added field
# ---------------------------------------------------------------------------
def test_mod_set_property_roundtrip_then_parse(mod_fixture: Path) -> None:
    """After ``mod edit set-property`` adds a field, the field persists in the
    file and can be set again idempotently.

    NOTE: the full ``pcb sync`` refresh-from-custom-library path is not
    exercised here (it requires a project fp-lib-table pointing at the local
    library and a board referencing it, which is not deterministically
    buildable in this fixture set). This asserts the ``.kicad_mod`` retains the
    field and ``_set_or_add_fp_property`` round-trips through the file — the
    invariant that the refresh path relies on.
    """
    pcb_edit, _ = _import_scripts()
    run_cli(
        "mod", "edit", "set-property",
        str(mod_fixture), "LCSC", "C194427",
    )
    text = mod_fixture.read_text(encoding="utf-8")
    assert '(property "LCSC" "C194427"' in text
    # Setting the same value again is a no-op.
    out = run_cli(
        "mod", "edit", "set-property",
        str(mod_fixture), "LCSC", "C194427",
        "--dry-run",
    )
    assert out["changed"] is False
    assert not out.get("diff")
