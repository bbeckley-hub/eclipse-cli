import gzip
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import eclipse_cli as cli


def write_text(path, text, gz=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if gz:
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            handle.write(text)
    else:
        path.write_text(text, encoding="utf-8")


def gene_frame(accessions):
    return pd.DataFrame({"accession": accessions})


def load_builder():
    path = Path(__file__).parents[1] / "scripts" / "build_master_tsv.py"
    spec = importlib.util.spec_from_file_location("eclipse_build_master", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mutation_gene_symbol_and_duplicate_header(tmp_path):
    path = tmp_path / "gene_annotation" / "mutation_all.tsv"
    write_text(
        path,
        "accession\tgene_symbol\telement_name\taccession\n"
        "GCA_000000001.1\tgyrA_S83L\tDNA gyrase\tWP_000000001.1\n"
        "GCF_000000002.1.fna\tgyrA_S83L\tDNA gyrase\tWP_000000002.1\n",
    )
    frame = cli.read_tsv(path)
    assert "reference_accession" in frame.columns

    master = gene_frame(["GCA_000000001.1", "GCA_000000002.1", "GCA_000000003.1"])
    result = cli.filter_mutation(master, tmp_path, "gyrA_S83L", match_all=True)
    assert result["accession"].tolist() == [
        "GCA_000000001.1",
        "GCA_000000002.1",
    ]

    with pytest.raises(SystemExit) as error:
        cli.filter_mutation(master, tmp_path, "not_a_mutation", match_all=True)
    assert error.value.code == 1


def test_vfdb_gcf_accessions_join_to_gca_master(tmp_path):
    path = tmp_path / "gene_annotation" / "vfdb_all.tsv"
    write_text(
        path,
        "accession\tgene\n"
        "GCF_000000001.1.fna\taap\n"
        "GCA_000000002.1.fna\tiutA\n"
        "WP_000000003.1\taap\n",
    )
    master = gene_frame(["GCA_000000001.1", "GCA_000000002.1", "GCA_000000003.1"])
    result = cli.filter_vir(master, tmp_path, "aap,iutA", match_all=False)
    assert result["accession"].tolist() == [
        "GCA_000000001.1",
        "GCA_000000002.1",
    ]


def test_missing_gene_column_is_fatal(tmp_path):
    path = tmp_path / "gene_annotation" / "amr_all.tsv"
    write_text(path, "accession\twrong_column\nGCA_000000001.1\tgeneA\n")
    with pytest.raises(SystemExit) as error:
        cli.filter_amr(gene_frame(["GCA_000000001.1"]), tmp_path, "geneA", True)
    assert error.value.code == 1


def test_any_unions_genes_across_modules(tmp_path):
    write_text(
        tmp_path / "gene_annotation" / "amr_all.tsv",
        "accession\tgene\n"
        "GCA_000000001.1\tgeneA\n"
        "GCA_000000002.1\tgeneA\n",
    )
    write_text(
        tmp_path / "gene_annotation" / "vfdb_all.tsv",
        "accession\tgene\n"
        "GCA_000000002.1\tgeneB\n"
        "GCA_000000003.1\tgeneB\n",
    )
    master = gene_frame(["GCA_000000001.1", "GCA_000000002.1", "GCA_000000003.1"])
    args = SimpleNamespace(
        amr="geneA", vir="geneB", plasmid=None, mutation=None,
        any=True, debug=False,
    )
    result = cli.apply_gene_filters(master, tmp_path, args)
    assert result["accession"].tolist() == master["accession"].tolist()

    args.any = False
    result = cli.apply_gene_filters(master, tmp_path, args)
    assert result["accession"].tolist() == ["GCA_000000002.1"]


def test_zero_quality_thresholds_and_missing_st(tmp_path, capsys):
    write_text(
        tmp_path / "master" / "eclipse_master.tsv",
        "accession\tmlst_st\tcheckm_completeness\tcheckm_contamination\n"
        "GCA_000000001.1\t131\t99\t0\n"
        "GCA_000000002.1\t-\t99\t1\n"
        "GCA_000000003.1\t10\t50\t0\n"
        "GCA_000000004.1\t\t\t\n",
    )

    def count(*flags):
        with pytest.raises(SystemExit) as error:
            cli.main(["--data-dir", str(tmp_path), *flags, "--count", "--quiet"])
        assert error.value.code == 0
        return capsys.readouterr().out.strip().replace(",", "")

    assert count("--max-contamination", "0") == "2"
    assert count("--min-completeness", "0") == "3"
    assert count("--has-st") == "2"


def test_builder_reads_gzip_and_flat_mlst(tmp_path):
    builder = load_builder()
    header = "accession\tST\tAllele_Profile\tadk\tfumC\tgyrB\ticd\tmdh\tpurA\trecA\n"
    rows = (
        "GCA_000000001.1\t131\tprofile\t1\t11\t4\t8\t8\t8\t2\n"
        "GCA_000000002.1\t10\tprofile\tHIGH\t2\t11\t4\t8\t8\t8\t2\n"
    )
    path = tmp_path / "mlst_all.tsv.gz"
    write_text(path, header + rows, gz=True)
    frame = builder.read_mlst(path)
    assert len(frame) == 2
    assert frame.loc[1, "ST"] == "10"
    assert frame.loc[1, "adk"] == "2"
    assert builder.source_path(tmp_path, "mlst", "mlst_all.tsv") == tmp_path / "mlst_all.tsv"


def test_builder_rejects_unrecognized_ragged_rows(tmp_path):
    builder = load_builder()
    path = tmp_path / "mlst_all.tsv"
    write_text(
        path,
        "accession\tST\tAllele_Profile\tadk\n"
        "GCA_000000001.1\t131\tprofile\t1\tunexpected\textra\n",
    )
    with pytest.raises(ValueError, match="expected 4 fields"):
        builder.read_mlst(path)
