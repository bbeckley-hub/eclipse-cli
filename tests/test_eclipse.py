import csv
import json
import zipfile
from pathlib import Path

from eclipse_cli import cmd_init, main
from eclipse_data import write_master
from scripts.build_data_bundle import build_bundle
from scripts.build_master_tsv import main as build_master_main


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(data_dir: Path, flat: bool = False) -> Path:
    def path(relative: str) -> Path:
        return data_dir / (Path(relative).name if flat else relative)

    _write(
        path("metadata/eclipse_metadata.tsv"),
        "accession\tcountry\tcountry_raw\tregion\tsource\tsource_raw\thost\tyear\tbiosample\tbioproject\n"
        "GCF_000000001.1\tUnited States\tUSA\tNorth America\tblood\thuman\tHomo sapiens\t2020\tSAMN1\tPRJNA1\n"
        "GCF_000000002.1\tGhana\tGhana\tAfrica\tfood\tmarket\tChicken\t2019\tSAMN2\tPRJNA2\n",
    )
    _write(
        path("mlst/mlst_all.tsv"),
        "accession\tST\tAllele_Profile\tadk\tfumC\tgyrB\ticd\tmdh\tpurA\trecA\n"
        "GCA_000000001.1.fna\t131\tadk(1)-fumC(2)-gyrB(3)-icd(4)-mdh(5)-purA(6)-recA(7)\tHIGH\t1\t2\t3\t4\t5\t6\t7\n"
        "GCA_000000001.1.fna\t131\tadk(1)-fumC(2)-gyrB(3)-icd(4)-mdh(5)-purA(6)-recA(7)\t1\t2\t3\t4\t5\t6\t7\n"
        "GCF_000000003.1.fna\t10\tadk(1)-fumC(2)-gyrB(3)-icd(4)-mdh(5)-purA(6)-recA(7)\t1\t2\t3\t4\t5\t6\t7\n",
    )
    _write(
        path("phylogroup/phylogroup_all.tsv"),
        "accession\tClermont_Type\tStatus\tFile_Path\n"
        "GCA_000000001.1\tB2\tCompleted\tGCA_000000001.1.fna\n"
        "GCF_000000003.1\tA\tCompleted\tGCF_000000003.1.fna\n",
    )
    _write(
        path("serotype/serotype_all.tsv"),
        "accession\tSerotype\tO_Type\tH_Type\tGenes_Found\tConfidence\tStatus\tFile_Path\n"
        "GCA_000000001.1\tO25:H4\tO25\tH4\tfliC_1\tHigh\tCompleted\tGCA_000000001.1.fna\n"
        "GCF_000000003.1\tO157:H7\tO157\tH7\tfliC_2\tHigh\tCompleted\tGCF_000000003.1.fna\n",
    )
    _write(
        path("chtype/chtyper_all.tsv"),
        "accession\tFumC_Type\tFumC_Identity\tFumC_Coverage\tFimH_Type\tFimH_Identity\tFimH_Coverage\tStatus\tFile_Path\n"
        "GCA_000000001.1\tfumC14\t100.00\t469/469\tfimH30\t100.00\t489/489\tCompleted\tGCA_000000001.1.fna\n"
        "GCF_000000003.1\tfumC1\t100.00\t469/469\tfimH1\t100.00\t489/489\tCompleted\tGCF_000000003.1.fna\n",
    )
    _write(
        path("gene_annotations/amr_all.tsv"),
        "accession\tgene\tnum_hits\tidentities\tdatabase\tgene_type\tclass\tsubclass\tscope\telement_name\n"
        "GCA_000000001.1\tblaCTX-M-15\t1\t100.00\t\tAMR\tBETA-LACTAM\tCEPHALOSPORIN\tcore\tCTX\n"
        "GCF_000000003.1\ttet(A)\t1\t100.00\t\tAMR\tTETRACYCLINE\tTETRACYCLINE\tcore\tTetA\n",
    )
    _write(
        path("gene_annotations/vfdb_all.tsv"),
        "accession\tsequence\tstart\tend\tstrand\tgene\tcoverage\tcoverage_map\tgaps\tcoverage_percent\tidentity_percent\tdatabase\taccession\tproduct\tresistance\tgenome\n"
        "GCA_000000001.1.fna\tNA\tNA\tNA\tNA\tiutA\tNA\tNA\tNA\tNA\tNA\tvfdb\tNA\tiutA\t\tGCF_000000001.1\n",
    )
    _write(
        path("gene_annotations/plasmid_all.tsv"),
        "accession\tgene\tnum_hits\tidentities\tdatabase\tref_accession\n"
        "GCA_000000001.1\tIncFIA\t1\t100.00\tPlasmidFinder\tCP1\n",
    )
    _write(
        path("gene_annotations/mutation_all.tsv"),
        "accession\tgene_symbol\telement_name\tclass\tsubclass\tcontig_id\tstart\tstop\tstrand\tcoverage\tidentity\taccession\n"
        "GCA_000000001.1\tgyrA_S83L\t\tISONIAZID\tISONIAZID\tctg\t1\t2\t+\t100.00\t100.00\tWP_1\n",
    )
    return data_dir


def _count(capsys, data_dir: Path, *args: str) -> str:
    result = main(["--data-dir", str(data_dir), *args, "--count", "--quiet"])
    captured = capsys.readouterr()
    assert result == 0, captured.err
    return captured.out.strip()


def test_master_repairs_and_preserves_accessions(tmp_path):
    data_dir = _fixture(tmp_path / "data")
    master, manifest_path, report = write_master(data_dir, version="0.1.0")
    with master.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert len(rows) == 4
    assert report["rows"] == 4
    assert report["stats"]["metadata_rows"] == 2
    assert report["stats"]["typing_only_rows"] == 2
    assert report["stats"]["unresolved_typing_accessions"] == ["GCF_000000003.1"]
    assert report["stats"]["typing"]["mlst"]["quality_fields_repaired"] == 1
    by_accession = {row["accession"]: row for row in rows}
    assert by_accession["GCA_000000001.1"]["canonical_accession"] == "GCF_000000001.1"
    assert by_accession["GCA_000000001.1"]["mlst_st"] == "131"
    assert by_accession["GCA_000000001.1"]["phylogroup"] == "B2"
    assert by_accession["GCF_000000002.1"]["country"] == "Ghana"
    assert json.loads(manifest_path.read_text())["master_sha256"] == report["master_sha256"]


def test_cli_typing_genes_config_and_exports(tmp_path, capsys):
    data_dir = _fixture(tmp_path / "data")
    write_master(data_dir, version="0.1.0")
    assert _count(capsys, data_dir, "--st", "ST131") == "1"
    assert _count(
        capsys, data_dir, "--st", "131", "--phylogroup", "B2",
        "--serotype", "O25b:H4", "--o", "25b", "--h", "4",
        "--fumc", "14", "--fimh", "30",
    ) == "1"
    assert _count(capsys, data_dir, "--lineage", "ST131") == "1"
    assert _count(capsys, data_dir, "--amr", "blaCTX-M-15", "--vfdb", "iutA", "--plasmid", "IncFIA", "--mutation", "gyrA_S83L") == "1"
    assert _count(capsys, data_dir, "--amr", "tetA") == "1"
    assert _count(capsys, data_dir, "--amr", "blaCTX-M-15,tetA", "--any") == "2"
    assert _count(capsys, data_dir, "--continent", "Africa") == "1"
    assert main(["--data-dir", str(data_dir), "--amr", "not_a_gene", "--count", "--quiet"]) == 1
    capsys.readouterr()

    config = tmp_path / "query.json"
    config.write_text(json.dumps({"lineage": "ST131", "country": "USA", "count": True}))
    assert main(["--data-dir", str(data_dir), "--config", str(config), "--quiet"]) == 0
    assert capsys.readouterr().out.strip() == "1"

    output = tmp_path / "result"
    assert main(["--data-dir", str(data_dir), "--st", "131", "--format", "tsv,accession", "-o", str(output), "--quiet"]) == 0
    capsys.readouterr()
    assert len(output.with_suffix(".tsv").read_text().splitlines()) == 2
    assert output.with_suffix(".txt").read_text().splitlines() == ["GCA_000000001.1"]


def test_flat_bundle_is_deterministic_and_init_verifies(tmp_path, capsys):
    data_dir = _fixture(tmp_path / "flat", flat=True)
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    _, first_sidecar, first_digest = build_bundle(data_dir, first, "0.1.0")
    _, second_sidecar, second_digest = build_bundle(data_dir, second, "0.1.0")
    assert first_digest == second_digest
    assert first.read_bytes() == second.read_bytes()
    assert first_sidecar.read_text().split()[0] == first_digest
    assert second_sidecar.read_text().split()[0] == second_digest
    with zipfile.ZipFile(first) as archive:
        assert archive.read("DATA_VERSION") == b"0.1.0\n"

    installed = tmp_path / "installed"
    assert cmd_init(["--from-file", str(first), "--output", str(installed), "--quiet"]) == 0
    capsys.readouterr()
    assert _count(capsys, installed, "--st", "131") == "1"

    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    Path(str(bad) + ".sha256").write_text("0" * 64 + "  bad.zip\n")
    assert cmd_init(["--from-file", str(bad), "--output", str(tmp_path / "bad-install"), "--quiet"]) == 1
    capsys.readouterr()


def test_flat_layout_builds_master_in_memory(tmp_path, capsys):
    data_dir = _fixture(tmp_path / "flat", flat=True)
    assert _count(capsys, data_dir, "--st", "131") == "1"
    assert _count(capsys, data_dir, "--amr", "blaCTX-M-15") == "1"


def test_builder_discovers_extracted_bundle_directory(tmp_path, capsys):
    data_dir = _fixture(tmp_path / "data" / "eclipse_data_all", flat=True)
    assert build_master_main(["--data-dir", str(tmp_path)]) == 0
    assert (data_dir / "master" / "eclipse_all.tsv").is_file()
    assert (data_dir / "master" / "eclipse_manifest.json").is_file()
    assert "4 rows" in capsys.readouterr().out
