# script/main_controller.py (终极解决方案)

import os
import re
import glob

from build_and_parse import run_clang, parse_clang_output, parse_redefinition_errors, \
    parse_conflicting_types_errors, parse_prototypes_from_errors, parse_prototypes_from_usage_errors
from file_writer import add_typedef_to_header, add_include_to_source, create_stub_header, create_or_update_stubs
from error_logger import log_missing_functions_to_csv

# --- 配置 ---
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
TARGET_PROJECT_NAME = "vxnfsd-master"
TARGET_PROJECT_PATH = os.path.join(PROJECT_ROOT, "test", TARGET_PROJECT_NAME)
PC_BUILD_PATH = os.path.join(SCRIPT_DIR, "bin")
STUBS_DIR = os.path.join(PC_BUILD_PATH, "stubs")
STUBS_INCLUDE_DIR = os.path.join(STUBS_DIR, "include")
CSV_LOG_FILE = os.path.join(SCRIPT_DIR, 'hardware_dependency_log.csv')


def find_symbols_in_project(symbols_to_check, project_c_files):
    """在项目自身的.c文件中搜索符号定义，以避免为其创建重复的桩。"""
    defined_symbols = set()
    for symbol in symbols_to_check:
        pattern = re.compile(
            r'^\s*(?:\w+\s+)*\*?\s*' + re.escape(symbol) + r'\s*(\([^)]*\)\s*\{|\[.*\]\s*;|=\s*.*[;{])', re.MULTILINE)
        for c_file in project_c_files:
            try:
                with open(c_file, 'r', encoding='utf-8', errors='ignore') as f:
                    if pattern.search(f.read()):
                        defined_symbols.add(symbol)
                        break
            except IOError:
                continue
    return defined_symbols


def main(project_name, c_files, base_path, stubs_path):
    """主编译和修复循环。"""
    output_dll = os.path.join(base_path, 'bin', f'{project_name}_app.dll')
    include_path = os.path.join(stubs_path, 'include')
    os.makedirs(include_path, exist_ok=True)

    max_rounds = 50
    for i in range(1, max_rounds + 1):
        print(f"\n==================== [编译轮次: {i}] ====================\n")
        stubs_c_file = os.path.join(stubs_path, 'stubs.c')
        if os.path.exists(stubs_c_file) and stubs_c_file not in c_files:
            c_files.append(stubs_c_file)

        clang_command = [
                            'clang', '-shared', '-nostdinc', '-g', '-Wall', '-Wno-implicit-int',
                            '-Wno-deprecated-non-prototype', '-Wno-deprecated-declarations',
                            '-Wno-incompatible-pointer-types', '-Wno-int-to-pointer-cast',
                            '-Wno-pointer-to-int-cast', '-Wno-unused-variable', '-Wno-switch',
                            '-Wno-incompatible-library-redeclaration', '-Wno-builtin-requires-header',
                            '-include', os.path.join(include_path, 'pc_vx_types.h'),
                            f'-I{os.path.join(base_path, "test", project_name)}', f'-I{include_path}',
                            f'-I{stubs_path}', '-o', output_dll
                        ] + c_files

        print(f"--- [COMPILE] 执行命令: {' '.join(clang_command)}")
        return_code, stdout, stderr = run_clang(clang_command)

        if return_code == 0:
            print("\n--- [SUCCESS] 编译成功！桩文件已生成。")
            break

        fixed_something = False
        missing_headers, unknown_types, undefined_functions_details = parse_clang_output(stderr)

        if undefined_functions_details:
            log_missing_functions_to_csv(undefined_functions_details, CSV_LOG_FILE)

        undefined_functions = [detail['function'] for detail in undefined_functions_details]

        # 将所有原型解析器合并到一个字典中
        prototypes_to_fix = {}

        # 合并从使用错误中推断的原型 (最优先)
        usage_prototypes = parse_prototypes_from_usage_errors(stderr)
        for func, proto in usage_prototypes.items():
            prototypes_to_fix.setdefault("stubs.h", []).append(proto)

        # 合并从类型冲突中推断的原型
        conflicting_prototypes = parse_conflicting_types_errors(stderr)
        for header, protos in conflicting_prototypes.items():
            prototypes_to_fix.setdefault(header, []).extend(
                p for p in protos if p not in prototypes_to_fix.get(header, []))

        # 合并从错误信息中直接解析的原型
        prototypes_from_errors = parse_prototypes_from_errors(stderr)
        for func, proto in prototypes_from_errors.items():
            prototypes_to_fix.setdefault("stubs.h", []).append(proto)

        symbols_to_convert = parse_redefinition_errors(stderr)

        if unknown_types:
            if add_typedef_to_header(os.path.join(include_path, 'pc_vx_types.h'), unknown_types[0]):
                fixed_something = True
                continue
        if missing_headers:
            header_to_fix = missing_headers[0]
            create_stub_header(os.path.join(include_path, header_to_fix['header_name']))
            if add_include_to_source(header_to_fix['source_file'], header_to_fix['header_name']):
                fixed_something = True
                continue

        project_c_files = [f for f in c_files if TARGET_PROJECT_NAME in f]
        internally_defined = find_symbols_in_project(undefined_functions, project_c_files)
        if internally_defined:
            print(f"--- [INFO] 忽略已在项目内部定义的符号: {internally_defined}")
            undefined_functions = [f for f in undefined_functions if f not in internally_defined]

        all_functions_to_process = set(undefined_functions)

        functions_with_good_prototypes = set()
        for header, proto_list in prototypes_to_fix.items():
            for proto in proto_list:
                match = re.search(r'\b([a-zA-Z_]\w*)\s*\(', proto)
                if match:
                    functions_with_good_prototypes.add(match.group(1))

        all_functions_to_process -= functions_with_good_prototypes

        if all_functions_to_process or symbols_to_convert or prototypes_to_fix:
            print(
                f"--- [STUB FIX] 检测到 {len(all_functions_to_process)} 个新函数, {len(symbols_to_convert)} 个符号修正, {len(prototypes_to_fix)} 个原型更新。")
            header_search_dirs = [include_path, TARGET_PROJECT_PATH]

            was_file_modified = create_or_update_stubs(
                stubs_c_file, list(all_functions_to_process),
                prototypes_to_fix, symbols_to_convert, header_search_dirs
            )

            includes_added = False
            source_files_with_errors = set(d['file'] for d in undefined_functions_details if os.path.exists(d['file']))
            for source_file in source_files_with_errors:
                if add_include_to_source(source_file, "stubs.h"):
                    includes_added = True

            if was_file_modified or includes_added:
                fixed_something = True
                continue

        if not fixed_something:
            print("\n!!!!!!!!!!!!!!!!!!!! [编译停滞] !!!!!!!!!!!!!!!!!!!!")
            print("脚本无法自动修复更多错误，但编译仍失败。请检查以下根本性错误：")
            print(stdout + stderr)
            break
    else:
        print(f"\n--- [HALTED] 已达到最大编译轮次 ({max_rounds})，但编译仍未成功。")


if __name__ == "__main__":
    project_name = TARGET_PROJECT_NAME
    base_path = SCRIPT_DIR
    stubs_path = STUBS_DIR
    c_files_path = os.path.join(PROJECT_ROOT, "test", project_name)
    c_files = glob.glob(os.path.join(c_files_path, '*.c'))

    if not c_files:
        print(f"错误: 在目录 '{c_files_path}' 中找不到任何 .c 文件。")
    else:
        # --- 终极修正#2：创建包含完整（但空）结构体定义的头文件 ---
        os.makedirs(STUBS_INCLUDE_DIR, exist_ok=True)

        # 预创建 pc_vx_types.h
        types_header = os.path.join(STUBS_INCLUDE_DIR, 'pc_vx_types.h')
        if not os.path.exists(types_header):
            with open(types_header, 'w', encoding='utf-8') as f:
                f.write("#ifndef PC_VX_TYPES_H\n#define PC_VX_TYPES_H\n\n")
                f.write("/* Provide basic, empty struct definitions to resolve incomplete type errors */\n")
                f.write("struct symtab { int nsymbols; };\n")  # 关键：添加 nsymbols 成员
                f.write("struct SVCXPRT { int placeholder; };\n")
                f.write("struct XDR { int placeholder; };\n\n")
                f.write("/* Now, create typedefs that are compatible with vxWorks.h */\n")
                f.write("typedef struct symtab SYMTAB;\n")
                f.write("typedef struct SVCXPRT SVCXPRT;\n")
                f.write("typedef struct XDR XDR;\n")
                f.write("typedef SYMTAB* SYMTAB_ID;\n")
                f.write("typedef int BOOL;\n\n")
                f.write("#endif // PC_VX_TYPES_H\n")

        # 预创建 stubs.h
        stubs_header = os.path.join(STUBS_INCLUDE_DIR, 'stubs.h')
        if not os.path.exists(stubs_header):
            with open(stubs_header, 'w', encoding='utf-8') as f:
                f.write("#ifndef STUBS_H\n#define STUBS_H\n\n#endif /* STUBS_H */\n")
        # --- 修正结束 ---

        main(project_name, c_files, base_path, stubs_path)