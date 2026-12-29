"""Core tests for key-person-lead-workflow (TDD: written before implementation)."""
import os
import sys
import tarfile
import io

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import parsers, db, importer, matcher  # noqa: E402


# ---------------------------------------------------------------------------
# parser fixtures
# ---------------------------------------------------------------------------

TYC_HEADER = ("canban_num,canbaorenshu,chenglitime,cityid,cityname,comindustry,comname,comtype,"
              "comtypeid,dengjijiguan,edittime,email,fadingdaibiao,gongshanghao,govid,govname,"
              "industry_level1_id,industry_level2_id,industry_level3_id,isemail,islink,ismobile,"
              "jingyingfanwei,jingyingstatus,jingyingstatusid,linkurl,mobile,name,nashuirenshibihao,"
              "proid,proname,qixian,renyuanguimo,sourcetype,unionid,xinyongdaima,zhuce_money,"
              "zhuceaddress,zhucemoney,zuzhijigoudaima")

TYC_ROW_1 = ('0,"0","2015-04-16T00:00:00",38,"镇江市","零售业","丹阳市云阳镇顺天保键品经营部","个体工商户",'
             '5,null,"2021-02-28T00:49:16.2796033+08:00",,"邵红军","321181600780909",1266,"丹阳市",305,316,0,'
             '0,0,1,"保键品零售","在业",1,,"13706106267","丹阳市云阳镇顺天保键品经营部",,23,"江苏",null,null,5,'
             '"https://www.tianyancha.com/search?key=x","","10.0","丹阳市丹凤北路161-171号","10万人民币",'
             '"MA2F12BR6A"')
TYC_ROW_2 = ('0,"0","2012-08-29T00:00:00",206,"嘉兴市","零售业","嘉善县魏塘街道杨宁日用品店","个体工商户",'
             '5,null,"2021-02-28T00:49:16.3810593+08:00","yang@example.com","杨宁","330421640031971",2496,'
             '"嘉善县",305,316,0,0,0,0,"零售;其他日用品","存续",2,,"-","嘉善县魏塘街道杨宁日用品店",,67,"浙江",'
             'null,null,5,"https://www.tianyancha.com/search?key=y","92330421MA2F12BR6A","2.0",'
             '"嘉善县嘉善商城广场77-1号","2万人民币","MA2F12BR6A"')


def make_tyc_tar(path, rows):
    inner = os.path.join(os.path.dirname(path), "Elasticsearch.txt")
    with open(inner, "w", encoding="utf-8") as f:
        f.write(TYC_HEADER + "\n")
        for r in rows:
            f.write(r + "\n")
    with tarfile.open(path, "w:gz") as tf:
        tf.add(inner, arcname="Elasticsearch.txt")
    os.remove(inner)


CN148_HEADER = "email,tel,entity,regno,legal,oldname,taxno,licenseno,lat,lon" + "," * 25
CN148_ROW_1 = ("huhui@jiaquanip.cn,020-38061202,020-61789536,广州嘉权专利商标事务所有限公司开发区分公司,"
               "91440101MA59K0Y26X,胡辉,广州嘉权专利商标事务所有限公司开发区分公司,91440101MA59K0Y26X,"
               "4.40108E+14,23.17239,113.45906" + "," * 24)
CN148_ROW_2 = ("179099821@qq.com,,深圳市汇金国藩商贸有限公司,91440300MA5DC7NH8Q,胡亚耐,"
               "深圳市汇金国藩商贸有限公司,91440300MA5DC7NH8Q,440301116062750,22.78077,113.88191" + "," * 25)


def make_cn148_csv(path, rows):
    with open(path, "wb") as f:
        f.write((CN148_HEADER + "\n").encode("gbk"))
        for r in rows:
            f.write((r + "\r\n").encode("gbk"))


# ---------------------------------------------------------------------------
# parser tests
# ---------------------------------------------------------------------------

def test_parse_cn148_parts_with_extra_phones():
    rec = parsers.parse_cn148_line(CN148_ROW_1)
    assert rec["company"] == "广州嘉权专利商标事务所有限公司开发区分公司"
    assert rec["legal_person"] == "胡辉"
    assert rec["reg_no"] == "91440101MA59K0Y26X"
    assert "020-38061202" in rec["phone"]
    assert "020-61789536" in rec["phone"]
    assert rec["email"] == "huhui@jiaquanip.cn"


def test_parse_cn148_parts_short_row():
    rec = parsers.parse_cn148_line(CN148_ROW_2)
    assert rec["company"] == "深圳市汇金国藩商贸有限公司"
    assert rec["legal_person"] == "胡亚耐"
    assert rec["phone"] == ""
    assert rec["email"] == "179099821@qq.com"


def test_parse_cn148_handles_non_company_suffix_names():
    line = ",,阳春市春湾镇德姿美电器网络销售点,92441781MA511BU97T,钟华新,阳春市春湾镇德姿美电器网络销售点,-,,22.43646,111.93828" + "," * 25
    rec = parsers.parse_cn148_line(line)
    assert rec["company"] == "阳春市春湾镇德姿美电器网络销售点"
    assert rec["legal_person"] == "钟华新"


def test_iter_tyc(tmp_path):
    p = str(tmp_path / "sample.tar.gz")
    make_tyc_tar(p, [TYC_ROW_1, TYC_ROW_2])
    recs = list(parsers.iter_tyc(p))
    assert len(recs) == 2
    assert recs[0]["company"] == "丹阳市云阳镇顺天保键品经营部"
    assert recs[0]["legal_person"] == "邵红军"
    assert recs[0]["phone"] == "13706106267"
    assert recs[1]["phone"] == ""
    assert recs[1]["email"] == "yang@example.com"
    assert recs[1]["reg_no"].startswith("9233")


def test_iter_cn148(tmp_path):
    p = str(tmp_path / "148.csv")
    make_cn148_csv(p, [CN148_ROW_1, CN148_ROW_2])
    recs = list(parsers.iter_cn148(p))
    assert len(recs) == 2
    assert recs[0]["company"].startswith("广州嘉权")
    assert recs[1]["phone"] == ""


def test_detect_source(tmp_path):
    p_tyc = str(tmp_path / "200万天眼查.tar.gz")
    make_tyc_tar(p_tyc, [TYC_ROW_1])
    assert parsers.detect_source(p_tyc) == parsers.SOURCE_TYC
    p_csv = str(tmp_path / "148万中国企业.csv")
    make_cn148_csv(p_csv, [CN148_ROW_1])
    assert parsers.detect_source(p_csv) == parsers.SOURCE_CN148


# ---------------------------------------------------------------------------
# importer + db + search + matcher
# ---------------------------------------------------------------------------

@pytest.fixture()
def env(tmp_path):
    db_path = str(tmp_path / "test.db")
    conn = db.get_conn(db_path)
    db.init_db(conn)
    tyc_path = str(tmp_path / "200万天眼查.tar.gz")
    make_tyc_tar(tyc_path, [TYC_ROW_1, TYC_ROW_2])
    csv_path = str(tmp_path / "148万中国企业.csv")
    make_cn148_csv(csv_path, [CN148_ROW_1, CN148_ROW_2])
    yield conn, tyc_path, csv_path, tmp_path
    conn.close()


def test_import_tyc_and_search(env):
    conn, tyc_path, _, _ = env
    stats = importer.import_source(conn, parsers.SOURCE_TYC, tyc_path)
    assert stats["companies"] == 2
    assert stats["contacts"] == 2
    res = db.search_people(conn, "邵红军")
    assert len(res) == 1
    assert res[0]["company"] == "丹阳市云阳镇顺天保键品经营部"
    assert "13706106267" in res[0]["phone"]
    assert res[0]["role"] == "法定代表人"


def test_import_cn148_and_search(env):
    conn, _, csv_path, _ = env
    importer.import_source(conn, parsers.SOURCE_CN148, csv_path)
    res = db.search_people(conn, "胡辉")
    assert len(res) == 1
    assert "020-38061202" in res[0]["phone"]
    assert res[0]["company"].startswith("广州嘉权")
    # 无电话的法人也能按姓名找到
    res2 = db.search_people(conn, "胡亚耐")
    assert res2 and res2[0]["phone"] == ""


def test_search_companies(env):
    conn, tyc_path, csv_path, _ = env
    importer.import_source(conn, parsers.SOURCE_TYC, tyc_path)
    importer.import_source(conn, parsers.SOURCE_CN148, csv_path)
    res = db.search_companies(conn, "汇金国藩")
    assert len(res) == 1
    assert res[0]["name"] == "深圳市汇金国藩商贸有限公司"
    assert res[0]["legal_person"] == "胡亚耐"


def test_reimport_replaces_source(env):
    conn, tyc_path, _, _ = env
    importer.import_source(conn, parsers.SOURCE_TYC, tyc_path)
    importer.import_source(conn, parsers.SOURCE_TYC, tyc_path)
    st = db.stats(conn)
    assert st["sources"][parsers.SOURCE_TYC]["companies"] == 2
    assert st["totals"]["companies"] == 2
    assert st["sources"][parsers.SOURCE_TYC]["contacts"] == 2


def test_fill_workbook(env):
    import openpyxl

    conn, tyc_path, csv_path, tmp_path = env
    importer.import_source(conn, parsers.SOURCE_TYC, tyc_path)
    importer.import_source(conn, parsers.SOURCE_CN148, csv_path)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["公司名称", "姓名", "电话", "职位", "是否使用企业微信", "重要级"])
    ws.append(["丹阳市云阳镇顺天保键品经营部", None, None, None, None, "B+"])
    ws.append(["广州嘉权专利商标事务所有限公司开发区分公司", None, None, None, None, "A"])
    ws.append(["不存在的公司有限公司", None, None, None, None, "C"])
    src = str(tmp_path / "in.xlsx")
    out = str(tmp_path / "out.xlsx")
    wb.save(src)

    stats = matcher.fill_workbook(conn, src, out)
    assert stats["total"] == 3
    assert stats["matched"] == 2
    assert stats["unmatched"] == 1

    wb2 = openpyxl.load_workbook(out)
    ws2 = wb2.active
    rows = list(ws2.iter_rows(values_only=True))
    assert rows[0] == ("公司名称", "姓名", "电话", "职位", "是否使用企业微信", "重要级")
    assert rows[1][0] == "丹阳市云阳镇顺天保键品经营部"
    assert rows[1][1] == "邵红军"
    assert "13706106267" in str(rows[1][2])
    assert rows[1][3] == "法定代表人"
    assert rows[1][5] == "B+"
    assert rows[2][1] == "胡辉"
    assert "020-38061202" in str(rows[2][2])
    assert rows[3][1] is None and rows[3][5] == "C"


# ---------------------------------------------------------------------------
# 顺丰 SQL / 微信 TXT
# ---------------------------------------------------------------------------

SF_SQL_LINE = ("INSERT [dbo].[Big_1_shunfeng] ([name], [phone], [province], [city], [dist], [addr]) "
               "VALUES (N'孔祥新', N'15564153889', N'山东省', N'济南市', N'历下区', N'齐鲁软件园') \r\n")


def make_sf_sql(path):
    rows = [
        SF_SQL_LINE,
        "INSERT [dbo].[Big_1_shunfeng] ([name], [phone], [province], [city], [dist], [addr]) "
        "VALUES (N'', N'0000000', N'四川省', N'南充市', N'顺庆区', N'某小区')\r\n",
        "INSERT [dbo].[Big_1_shunfeng] ([name], [phone], [province], [city], [dist], [addr]) "
        "VALUES (N'O''Brien', N'13800138000', N'北京市', N'北京市', N'朝阳区', N'朝阳路1号')\r\n",
    ]
    body = "USE [BigData]\r\nGO\r\n" + "".join(rows) + "GO\r\n"
    with open(path, "wb") as f:
        f.write(b"\xff\xfe" + body.encode("utf-16-le"))


def test_parse_sf_line():
    rec = parsers.parse_sf_line(SF_SQL_LINE.strip())
    assert rec["name"] == "孔祥新"
    assert rec["phone"] == "15564153889"
    assert rec["address"] == "山东省济南市历下区齐鲁软件园"
    assert rec["role"] == "顺丰收件人"


def test_iter_sf_sql(tmp_path):
    p = str(tmp_path / "顺丰.sql")
    make_sf_sql(p)
    recs = list(parsers.iter_sf_sql(p))
    assert len(recs) == 3
    assert recs[0]["name"] == "孔祥新" and recs[0]["phone"] == "15564153889"
    assert recs[1]["phone"] == ""  # 0000000 占位号被清空
    assert recs[2]["name"] == "O'Brien"


def test_import_sf_and_search(env):
    conn, _, _, tmp_path = env
    p = str(tmp_path / "顺丰.sql")
    make_sf_sql(p)
    stats = importer.import_source(conn, parsers.SOURCE_SF, p)
    assert stats["contacts"] == 2  # 无名无电话的占位行被跳过
    assert stats["skipped"] == 1
    assert stats["companies"] == 0
    res = db.search_people(conn, "孔祥新")
    assert res and res[0]["phone"] == "15564153889"
    assert "齐鲁软件园" in res[0]["address"]
    assert res[0]["source"] == "sf"


WX_LINE_1 = ("jiuduyi,si_ctou0612,小雅,2020-12-24 12:07:06,|13747168|,http://x,13747172,"
             "is_deleted,雅雅子,interface,4010,wxid_krrqvkktgr0t22,3,wxid_mb3c1vm7jltu22")
WX_LINE_2 = (",si_ctou0612,姿然,2021-08-14 14:48:00,|16437620|,https://x,16568121,"
             "is_deleted,姿然,interface,3888,wxid_h8dqfypsuqsr22,3,wxid_x8o88vlt1xuj22")


def test_parse_wx_row():
    rec = parsers.parse_wx_row(WX_LINE_1.split(","))
    assert rec["name"] == "小雅"
    assert "wxid_krrqvkktgr0t22" in rec["wxid"]
    assert "jiuduyi" in rec["wxid"]
    assert rec["role"] == "微信"


def test_iter_wx_txt_and_import(env):
    conn, _, _, tmp_path = env
    p = str(tmp_path / "微信开放社区.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write(WX_LINE_1 + "\n" + WX_LINE_2 + "\n")
    assert parsers.detect_source(p) == parsers.SOURCE_WX
    recs = list(parsers.iter_wx_txt(p))
    assert len(recs) == 2
    stats = importer.import_source(conn, parsers.SOURCE_WX, p)
    assert stats["contacts"] == 2
    res = db.search_people(conn, "小雅")
    assert res and "wxid_krrqvkktgr0t22" in res[0]["wxid"]
    assert res[0]["source"] == "wx"


def test_search_people_returns_wxid_address(env):
    conn, _, _, tmp_path = env
    p = str(tmp_path / "顺丰.sql")
    make_sf_sql(p)
    importer.import_source(conn, parsers.SOURCE_SF, p)
    rows = db.search_people(conn, "孔祥新")
    assert "address" in rows[0] and "wxid" in rows[0]
    assert rows[0]["wxid"] == ""
