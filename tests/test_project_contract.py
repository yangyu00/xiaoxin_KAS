"""架构守护测试：校验配置命名与完整性、源码无硬编码口令、无反向依赖与动态扫描。"""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 只扫描交付源码；测试文件自身会提到被禁止的模式，避免自指误报
PY_FILES = sorted(
    p for p in ROOT.rglob("*.py") if "tests" not in p.relative_to(ROOT).parts
)

_PLAINTEXT_CREDENTIAL = re.compile(
    r"(password|client_secret|api_key)\s*=\s*[\"'][^\"']+[\"']", re.IGNORECASE
)

# Settings 中 Field(...) 无默认值、必须由 .env 提供的键
REQUIRED_ENV_KEYS = {
    "EXEC_LLM_API_KEY",
    "EXEC_LLM_BASE_URL",
    "EXEC_LLM_MODEL_NAME",
    "QUERY_KNOWLEDGE_BY_IDS_URL",
    "USER_INFO_API_URL",
    "GBASE_HOST",
    "GBASE_USER",
    "GBASE_PASSWORD",
    "NK_BALANCE_BASE_URL",
    "NK_BALANCE_CLIENT_ID",
    "NK_BALANCE_CLIENT_SECRET",
    "NK_BAOYUEFEI_BASE_URL",
    "NK_BAOYUEFEI_CLIENT_ID",
    "NK_BAOYUEFEI_CLIENT_SECRET",
}


def _env_keys(path: Path) -> set[str]:
    """按 dotenv 语法提取键名（忽略注释与空行）。"""
    keys: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        keys.add(line.split("=", 1)[0].strip())
    return keys


def _settings_schema_keys() -> set[str]:
    """从 Settings 类 AST 提取全部字段名（大写），作为环境变量命名的唯一依据。"""
    tree = ast.parse((ROOT / "app/config/settings.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    return {
        node.target.id.upper()
        for node in cls.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    }


def _source_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in PY_FILES)


class TestProjectContract(unittest.TestCase):
    def test_required_project_files_exist(self):
        for name in ("README.md", "pyproject.toml", ".env", ".env.example", ".gitignore"):
            self.assertTrue((ROOT / name).is_file(), f"缺少 {name}")

    def test_env_file_is_complete(self):
        env_path = ROOT / ".env"
        self.assertTrue(env_path.is_file(), ".env 应随项目一起交付")
        keys = _env_keys(env_path)
        missing = sorted(REQUIRED_ENV_KEYS - keys)
        self.assertEqual(missing, [], f".env 缺少必填项：{missing}")
        self.assertFalse((ROOT / ".idea").exists(), ".idea 不得进入仓库")

    def test_env_example_keys_are_covered(self):
        example_keys = _env_keys(ROOT / ".env.example")
        env_keys = _env_keys(ROOT / ".env")
        missing = sorted(example_keys - env_keys)
        self.assertEqual(missing, [], f".env 未覆盖示例中的字段：{missing}")

    def test_env_keys_match_settings_schema(self):
        """键名只认重构版 Settings 字段，不保留任何旧仓库命名 / 未被读取的键。"""
        schema = _settings_schema_keys()
        env_keys = _env_keys(ROOT / ".env")
        example_keys = _env_keys(ROOT / ".env.example")
        self.assertEqual(env_keys, schema, ".env 键名必须与 Settings 字段一一对应，不多不少")
        self.assertEqual(example_keys, schema, ".env.example 键名必须与 Settings 字段一一对应")
        self.assertNotIn("REDIS_HOST", env_keys, "不得保留旧仓库未被代码读取的历史键")

    def test_no_plaintext_credential_assignment(self):
        offenders = [
            str(p.relative_to(ROOT))
            for p in PY_FILES
            if _PLAINTEXT_CREDENTIAL.search(p.read_text(encoding="utf-8"))
        ]
        self.assertEqual(offenders, [], f"源码疑似硬编码口令：{offenders}")

    def test_no_reverse_import_of_main(self):
        source = _source_text()
        self.assertNotIn("from app.main import", source)
        self.assertNotIn("import app.main", source)

    def test_no_dynamic_tool_discovery(self):
        source = _source_text()
        self.assertNotIn("import pkgutil", source, "工具注册应显式，不要动态扫描")
        self.assertNotIn("pkgutil.iter_modules", source, "工具注册应显式，不要动态扫描")

    def test_public_contract_is_documented(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for keyword in ("/multi_api", "text/event-stream", "[DONE]", "tool_monitor"):
            self.assertIn(keyword, readme)


if __name__ == "__main__":
    unittest.main()
