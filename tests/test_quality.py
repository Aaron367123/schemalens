from schemalens import AnalysisOptions, analyze
from schemalens.sources import CSVSource


def _kinds(a):
    return {(f.kind, f.table, f.columns[0]) for f in a.findings}


def test_shop_findings_exact(shop_analysis):
    assert _kinds(shop_analysis) == {
        ("orphaned_rows", "orders", "customer_id"),
        ("inconsistent_date_format", "orders", "order_date"),
        ("mixed_types", "products", "price"),
        ("case_variants", "customers", "country"),
        ("whitespace", "customers", "country"),
        ("empty_vs_null", "orders", "status"),
    }


def test_finding_counts_samples_and_severity(shop_analysis):
    f = {x.kind: x for x in shop_analysis.findings}
    assert f["orphaned_rows"].count == 2 and f["orphaned_rows"].samples == [999]
    assert f["orphaned_rows"].severity == "high"
    assert f["inconsistent_date_format"].count == 2
    assert f["mixed_types"].samples == ["TBD"]
    assert "Canada / canada" in f["case_variants"].samples[0]
    assert f["whitespace"].samples == ["' USA'"]
    assert f["empty_vs_null"].count == 2
    # sorted most severe first
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    sev = [order[x.severity] for x in shop_analysis.findings]
    assert sev == sorted(sev)


def _run(texts):
    return analyze(CSVSource.from_texts(texts), AnalysisOptions(ignore_declared=True))


def test_duplicate_and_null_keys():
    rows = "\n".join(f"{i},n{i}" for i in range(1, 31))
    a = _run({"items": "item_id,name\n" + rows + "\n5,again\n6,again2\n,missing\n"})
    kinds = _kinds(a)
    assert ("duplicate_key", "items", "item_id") in kinds
    assert ("null_in_key", "items", "item_id") in kinds
    dup = next(f for f in a.findings if f.kind == "duplicate_key")
    assert dup.count == 2 and dup.severity == "high"


def test_null_tokens_count_as_missing_not_as_mixed_types():
    rows = "\n".join(f"{i},{i * 3}" for i in range(1, 40)) + "\n40,N/A\n41,NULL\n"
    a = _run({"m": "m_id,amount\n" + rows})
    kinds = _kinds(a)
    assert ("empty_vs_null", "m", "amount") in kinds
    assert ("mixed_types", "m", "amount") not in kinds
    assert a.tables["m"].column("amount").inferred_type == "int"


def test_free_text_column_is_not_categorical():
    rows = "\n".join(f"{i},Unique sentence {i}" for i in range(1, 30)) + "\n30,unique sentence 1\n"
    a = _run({"t": "t_id,body\n" + rows})
    assert not any(f.kind == "case_variants" for f in a.findings)


def test_clean_data_has_no_findings():
    rows = "\n".join(f"{i},{['red', 'green', 'blue'][i % 3]},2024-01-{(i % 28) + 1:02d}" for i in range(1, 50))
    a = _run({"c": "c_id,colour,day\n" + rows})
    assert a.findings == []
