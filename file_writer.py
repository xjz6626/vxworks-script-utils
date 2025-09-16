# script/file_writer.py (最终解决方案)

import os
import re
from stub_generator import generate_stub_from_prototype, generate_stubs_for_functions


def generate_header_from_source(stubs_c_path, stubs_h_path):
    """
    读取 C 源文件 (stubs.c) 并为其所有函数生成一个头文件 (stubs.h)。
    """
    try:
        with open(stubs_c_path, 'r', encoding='utf-8') as f:
            c_content = f.read()
    except FileNotFoundError:
        # 如果 stubs.c 不存在，确保 stubs.h 至少是一个空的有效头文件
        if not os.path.exists(stubs_h_path):
            os.makedirs(os.path.dirname(stubs_h_path), exist_ok=True)
            with open(stubs_h_path, 'w', encoding='utf-8') as f:
                f.write("#ifndef STUBS_H\n#define STUBS_H\n\n#endif /* STUBS_H */\n")
        return

    # --- 核心修正：使用一个更简单、更健壮的正则表达式 ---
    # 这个正则表达式会查找所有看起来像函数定义的模式
    # 它匹配 (返回类型) (函数名) (参数列表) {
    pattern = re.compile(
        r'^(?!\s*#)([\w\s\*]+?)\s+([a-zA-Z_]\w*)\s*\((.*?)\)\s*\{',
        re.MULTILINE | re.DOTALL
    )

    declarations = set()
    for match in pattern.finditer(c_content):
        return_type = ' '.join(match.group(1).strip().split())
        func_name = match.group(2).strip()
        params = match.group(3).strip()

        # 重新构建一个干净的声明
        declaration = f"{return_type} {func_name}({params});"
        declarations.add(declaration)

    guard_name = os.path.basename(stubs_h_path).upper().replace('.', '_')

    # 构建头文件内容
    h_content = [f"#ifndef {guard_name}", f"#define {guard_name}\n"]
    h_content.extend(sorted(list(declarations)))
    h_content.append(f"\n#endif /* {guard_name} */\n")

    with open(stubs_h_path, 'w', encoding='utf-8') as f:
        f.write("\n".join(h_content))
    print(f"--- [HEADER GEN] 已生成/更新头文件: {os.path.basename(stubs_h_path)}")
    # --- 修正结束 ---


def create_or_update_stubs(stubs_c_path, functions_to_create, functions_to_update, symbols_to_convert_to_vars,
                           header_dirs):
    stubs_h_path = os.path.join(os.path.dirname(stubs_c_path), "include", "stubs.h")

    try:
        with open(stubs_c_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        content = (
            '#include "pc_vx_types.h"\n'
            '#include <stddef.h> /* For NULL */\n'
            '#include <stdio.h>  /* For FILE */\n'
            '#include <stdarg.h> /* For va_list */\n\n'
        )

    func_to_prototype = {}
    for header, proto_list in functions_to_update.items():
        for proto in proto_list:
            match = re.search(r'\b([a-zA-Z_]\w*)\s*\(', proto)
            if match:
                func_name = match.group(1)
                func_to_prototype[func_name] = proto

    functions_to_create_set = set(functions_to_create)
    modified = False

    for symbol_name in symbols_to_convert_to_vars:
        pattern = re.compile(r'(?:int|void)\s+' + re.escape(symbol_name) + r'\s*\([^)]*\)\s*\{.*?\}', re.DOTALL)
        if pattern.search(content):
            replacement = f"int {symbol_name} = 0;"
            if symbol_name == 'stderr':
                replacement = "FILE* stderr = NULL;"
            content = pattern.sub(replacement, content)
            print(f"--- [STUB CORRECT] 已将符号 '{symbol_name}' 从函数修正为变量。")
            modified = True
            if symbol_name in functions_to_create_set:
                functions_to_create_set.remove(symbol_name)

    for func_name, new_prototype in func_to_prototype.items():
        new_stub_impl = generate_stub_from_prototype(new_prototype)
        pattern = re.compile(r'((?:[\w\s\*]+)\s+' + re.escape(func_name) + r'\s*\([^)]*\)\s*\{[\s\S]*?^\})',
                             re.MULTILINE)

        match = pattern.search(content)
        if match:
            existing_stub_impl = match.group(1)
            if existing_stub_impl.strip() != new_stub_impl.strip():
                content = content.replace(existing_stub_impl, new_stub_impl)
                print(f"--- [STUB UPDATE] 已将函数 '{func_name}' 的原型更新。")
                modified = True
        else:
            print(f"--- [STUB CREATE] 根据原型为新函数 '{func_name}' 生成桩代码...")
            content += "\n" + new_stub_impl + "\n"
            modified = True

        if func_name in functions_to_create_set:
            functions_to_create_set.remove(func_name)

    existing_symbols = set(re.findall(r'^\w+\s*\*?\s+([a-zA-Z_]\w*)\s*\(', content, re.MULTILINE))
    truly_new_functions = [f for f in functions_to_create_set if f not in existing_symbols]

    if truly_new_functions:
        print(f"--- [STUB CREATE] 正在为 {len(truly_new_functions)} 个新函数生成桩代码...")
        new_stubs_map = generate_stubs_for_functions(truly_new_functions, header_dirs)
        for func_name, code_block in new_stubs_map.items():
            content += "\n" + code_block + "\n"
        modified = True

    with open(stubs_c_path, 'w', encoding='utf-8') as f:
        f.write(content)

    generate_header_from_source(stubs_c_path, stubs_h_path)

    return modified


def add_typedef_to_header(header_path, type_name):
    definition = f"typedef int {type_name};\n"
    try:
        with open(header_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
    except FileNotFoundError:
        lines = [f'#ifndef {os.path.basename(header_path).upper().replace(".", "_")}\n',
                 f'#define {os.path.basename(header_path).upper().replace(".", "_")}\n\n', '#endif\n']
    if any(f"typedef int {type_name};" in line for line in lines): return False
    endif_index = next((i for i, line in reversed(list(enumerate(lines))) if line.strip().startswith('#endif')), -1)
    insert_pos = endif_index if endif_index != -1 else len(lines)
    lines.insert(insert_pos, definition)
    if insert_pos > 0 and lines[insert_pos - 1].strip() != "": lines.insert(insert_pos, "\n")
    with open(header_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    print(f"--- [FILE WRITE] 已将 typedef '{type_name}' 添加到 {header_path}")
    return True


def add_include_to_source(source_file, header_name):
    """将 #include 指令添加到源文件中（如果尚不存在）。
    如果文件被修改则返回 True，否则返回 False。
    """
    include_line = f'#include "{header_name}"\n'
    try:
        with open(source_file, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()

        if any(line.strip() == include_line.strip() for line in lines):
            return False

        lines.insert(0, include_line)
        with open(source_file, 'w', encoding='utf-8') as f:
            f.writelines(lines)

        print(f"--- [FILE WRITE] 已将 '{include_line.strip()}' 添加到 {os.path.basename(source_file)}")
        return True

    except (FileNotFoundError, IOError) as e:
        print(f"--- [WARNING] 无法向 {source_file} 添加 include: {e}")
        return False


def create_stub_header(header_path):
    if os.path.exists(header_path): return
    os.makedirs(os.path.dirname(header_path), exist_ok=True)
    guard_name = os.path.basename(header_path).upper().replace('.', '_').replace('-', '_')
    content = (f"#ifndef {guard_name}\n#define {guard_name}\n\n"
               f"/* Stub for {os.path.basename(header_path)} */\n\n"
               f"#endif /* {guard_name} */\n")
    with open(header_path, 'w', encoding='utf-8') as f: f.write(content)