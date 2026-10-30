"""G11：SPA 静态托管（STATIC_DIST_DIR 指向前端构建产物时启用，内测同源部署）。

覆盖任务卡验收边界：
- 挂载后：/ 出 index.html、SPA 深链（/risk 等）回退 index.html 不 404、
  真实静态资产（/assets/*）正常命中、/api/v1/* 不被遮蔽；
- 未设置 STATIC_DIST_DIR：零行为变化（/ 仍 404）。
"""
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app

INDEX_HTML = (
    "<!doctype html><title>hssm-dist</title>"
    "<script src=/assets/app.js></script>"
)


@pytest.fixture
def dist_dir(tmp_path):
    """最小前端构建产物：index.html + 一份嵌套静态资产。"""
    assets = tmp_path / "assets"
    assets.mkdir()
    (tmp_path / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (assets / "app.js").write_text("console.log('app')", encoding="utf-8")
    return tmp_path


def _spa_client(monkeypatch, dist_dir) -> TestClient:
    """以指定 dist 目录重建应用实例（monkeypatch 结束自动还原配置）。"""
    monkeypatch.setattr(get_settings(), "static_dist_dir", str(dist_dir))
    return TestClient(create_app())


def test_root_serves_index(monkeypatch, dist_dir):
    client = _spa_client(monkeypatch, dist_dir)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "hssm-dist" in resp.text


@pytest.mark.parametrize("deep_link", ["/risk", "/report-preview", "/ocr-review/27"])
def test_spa_deep_link_falls_back_to_index(monkeypatch, dist_dir, deep_link):
    """SPA history 路由深链直接输入/刷新不得 404（回退 index.html 由前端路由接管）。"""
    client = _spa_client(monkeypatch, dist_dir)
    resp = client.get(deep_link)
    assert resp.status_code == 200
    assert "hssm-dist" in resp.text


def test_static_asset_not_shadowed(monkeypatch, dist_dir):
    """真实存在的静态资产按文件返回，不被深链回退改写。"""
    client = _spa_client(monkeypatch, dist_dir)
    resp = client.get("/assets/app.js")
    assert resp.status_code == 200
    assert resp.text == "console.log('app')"


def test_api_not_shadowed(monkeypatch, dist_dir):
    """/api/v1 路由优先于 SPA 挂载（health 返回 JSON 而非 index.html）。"""
    client = _spa_client(monkeypatch, dist_dir)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")


def test_disabled_when_unset():
    """未配置 STATIC_DIST_DIR 时零行为变化：无静态挂载，/ 返回 404。"""
    assert get_settings().static_dist_dir == ""
    client = TestClient(create_app())
    assert client.get("/").status_code == 404
