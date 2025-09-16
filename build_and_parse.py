# script/build_and_parse.py (终极解决方案)

import subprocess
import re
import os


def run_clang(command):
    """执行 clang 命令并捕获其输出。"""
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', errors='ignore'
        )
        return result.returncode, result.stdout, result.stderr + result.stdout
    except FileNotFoundError:
        print("错误: 'clang' 命令未找到。请确保 Clang 已安装并位于系统 PATH 中。")
        return -1, "", "错误: 'clang' 命令未找到。"
    except Exception as e:
        return -1, "", f"执行 clang 时发生未知错误: {e}"


def parse_prototypes_from_usage_errors(error_output):
    """从赋值、逻辑判断和参数数量错误中智能推断函数原型。"""
    prototypes = {}

    # 模式1: 从 'assigning to 'int' from incompatible type 'void'' 推断
    pattern1 = re.compile(r"error: assigning to .*? from incompatible type 'void'\n.*?=\s*(\w+)\(", re.DOTALL)
    for match in pattern1.finditer(error_output):
        func_name = match.group(1)
        if func_name not in prototypes:
            # 推断它返回 int 并且接受可变参数，以兼容多种调用方式
            prototype = f"int {func_name}(int dummy, ...);"
            print(f"--- [PROTOTYPE GUESSED] 从赋值错误推断 '{func_name}' 应返回 int: {prototype}")
            prototypes[func_name] = prototype

    # 模式2: 从 'invalid argument type 'void' to unary expression' 推断
    pattern2 = re.compile(r"error: invalid argument type 'void' to unary expression\n.*?if \(!(\w+)\(", re.DOTALL)
    for match in pattern2.finditer(error_output):
        func_name = match.group(1)
        if func_name not in prototypes:
            # 推断它返回 int 并且接受可变参数
            prototype = f"int {func_name}(int dummy, ...);"
            print(f"--- [PROTOTYPE GUESSED] 从逻辑判断错误推断 '{func_name}' 应返回 int: {prototype}")
            prototypes[func_name] = prototype

    # 模式3: 从 'too many arguments' 错误推断
    pattern3 = re.compile(r"error: too many arguments to function call, expected 0, have \d+\n.*?\s*(\w+)\(transp.*\);",
                          re.DOTALL)
    for match in pattern3.finditer(error_output):
        func_name = match.group(1)
        if func_name not in prototypes:
            # 如果它被调用时传递了多个参数，那它就不可能是 (void)
            prototype = f"int {func_name}(void* transp, ...);"
            print(f"--- [PROTOTYPE GUESSED] 从多参数调用错误推断原型: {prototype}")
            prototypes[func_name] = prototype

    return prototypes


def parse_clang_output(error_output):
    """从 Clang 的 stderr 中解析多种类型的编译和链接错误。"""
    missing_header_pattern = re.compile(r"(.+?):(\d+:\d+): fatal error: '(.+?)' file not found")
    unknown_type_pattern = re.compile(r"error: unknown type name '(\w+)'")
    undeclared_call_pattern = re.compile(
        r"(.+?):(\d+):\d+: (?:error|warning): (?:call to undeclared(?: library)? function|implicit declaration of function) '(\w+)'"
    )
    linker_error_pattern = re.compile(
        r".*?undefined reference to `?_?([a-zA-Z_]\w*)'?|error LNK\d+.*?symbol\s*_?([a-zA-Z_]\w*)")

    missing_headers = []
    unknown_types = []
    undefined_functions_details = []
    processed_funcs = set()

    for line in error_output.splitlines():
        call_match = undeclared_call_pattern.search(line)
        if call_match:
            file_path, line_num_str, func_name = call_match.groups()
            if func_name not in processed_funcs:
                undefined_functions_details.append({
                    'file': file_path.strip(), 'line': int(line_num_str),
                    'message': line.strip(), 'function': func_name
                })
                processed_funcs.add(func_name)
            continue
        header_match = missing_header_pattern.search(line)
        if header_match:
            source_file, _, header_name = header_match.groups()
            if header_name not in [h['header_name'] for h in missing_headers]:
                missing_headers.append({'source_file': source_file.strip(), 'header_name': header_name.strip()})
            continue
        type_match = unknown_type_pattern.search(line)
        if type_match:
            type_name = type_match.group(1).strip()
            if type_name not in unknown_types: unknown_types.append(type_name)
            continue

    for match in linker_error_pattern.finditer(error_output):
        func_name = next((g for g in match.groups() if g is not None), None)
        if func_name and func_name not in processed_funcs:
            undefined_functions_details.append({
                'file': 'N/A (Linker Error)', 'line': 'N/A',
                'message': match.group(0).strip(), 'function': func_name
            })
            processed_funcs.add(func_name)

    return missing_headers, unknown_types, undefined_functions_details


def parse_redefinition_errors(error_output):
    """从 Clang 的 stderr 中解析符号重定义错误。"""
    pattern = re.compile(r"error: redefinition of '(\w+)' as different kind of symbol")
    symbols = []
    for match in pattern.finditer(error_output):
        symbol = match.group(1).strip()
        if symbol not in symbols:
            print(f"--- [SYMBOL CORRECTION] 检测到符号 '{symbol}' 被错误定义，将修正。")
            symbols.append(symbol)
    return symbols


def parse_conflicting_types_errors(error_output):
    """从 Clang 的 stderr 中解析类型冲突错误，并提取正确的原型。"""
    pattern = re.compile(
        r"error: conflicting types for '(\w+)'"
        r".*?note: previous declaration is here.*?\n"
        r"\s*\d+\s*\|\s*(.*?);", re.DOTALL
    )
    prototypes = {}
    for match in pattern.finditer(error_output):
        func_name, proto_str = match.groups()
        prototype = proto_str.strip() + ";"
        header_file = "unknown.h"
        h_match = re.search(r"((?:[a-zA-Z]:)?[^:]+\.h):\d+:\d+: note:", error_output)
        if h_match: header_file = os.path.basename(h_match.group(1))
        print(f"--- [PROTOTYPE UPDATE] 从类型冲突中推断出新原型: {prototype} -> {header_file}")
        if header_file not in prototypes: prototypes[header_file] = []
        if prototype not in prototypes[header_file]: prototypes[header_file].append(prototype)
    return prototypes


def parse_prototypes_from_errors(error_output):
    """
    从 Clang 的错误信息中直接解析出完整的函数原型。
    """
    pattern = re.compile(
        r"call to undeclared(?: library)? function '(\w+)' with type '(.+?)'"
    )
    prototypes = {}
    for match in pattern.finditer(error_output):
        func_name = match.group(1).strip()
        func_type = match.group(2).strip()

        cleaned_type = re.sub(r'__attribute__\(\(.*?\)\)', '', func_type).strip()
        cleaned_type = re.sub(r';.*', '', cleaned_type).strip()

        parts = cleaned_type.split('(', 1)
        if len(parts) == 2:
            return_type = parts[0].strip()
            params = parts[1].rsplit(')', 1)[0]
            prototype = f"{return_type} {func_name}({params});"
            print(f"--- [PROTOTYPE PARSED] 从错误中提取出原型: {prototype}")
            if func_name not in prototypes:
                prototypes[func_name] = prototype
    return prototypes