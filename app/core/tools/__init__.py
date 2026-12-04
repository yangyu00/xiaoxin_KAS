import os
import importlib
import pkgutil

# 获取当前包的路径
package_dir = os.path.dirname(__file__)

# 遍历当前目录下的所有模块
for (_, name, _) in pkgutil.iter_modules([package_dir]):
    # 检查文件名是否以 '_tool.py' 结尾
    if not name.startswith('__'):
        # 构建完整的模块路径，例如: app.core.tools.***
        module_path = f"{__name__}.{name}"
        # 动态导入模块
        importlib.import_module(module_path)