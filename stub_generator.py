# script/stub_generator.py (最终解决方案)

import os
import re
import subprocess
from cxxheaderparser.simple import parse_string
from cxxheaderparser.parser import ParserOptions
from cxxheaderparser.types import Variable, Function


def get_default_return_value(return_type_str):
    clean_type = return_type_str.strip().replace('static', '').replace('const', '').strip()
    if '*' in clean_type or clean_type.endswith('_ID'): return "NULL"
    if clean_type in ['int', 'uint8_t', 'uint16_t', 'uint32_t', 'int8_t', 'int16_t', 'int32_t', 'size_t', 'bool',
                      'STATUS', 'SYM_TYPE', 'enum_t', 'long', 'short', 'char', 'bool_t', 'ssize_t', 'time_t',
                      'clock_t']:
        return "0"
    if clean_type.startswith('struct ') or clean_type.endswith('_t'): return f"({clean_type}){{0}}"
    if clean_type == "void": return None
    return "0"


def generate_stub_from_prototype(prototype_string):
    prototype_string = prototype_string.replace(';', '').strip()
    match = re.match(r'^(.*?)\b([a-zA-Z_]\w*)\s*\((.*)\)$', prototype_string)

    if not match:
        return f"/* 无法解析原型: {prototype_string} */\n"

    return_type, func_name, params_str = match.groups()
    return_type = return_type.strip()

    # --- 最终修正#3: 完美处理数组、指针和无名参数 ---
    params_with_names = []
    if params_str.strip() and params_str.strip() != 'void':
        # 按逗号分割参数，同时处理函数指针内的逗号
        param_types = re.split(r',(?![^\(]*\))', params_str)
        for i, p_type in enumerate(param_types):
            p_type_clean = p_type.strip()
            if not p_type_clean: continue

            if p_type_clean == '...':
                params_with_names.append('...')
                continue

            # 将 char[8] 或 char[] 这种形式统一转换成 char*
            p_type_clean = re.sub(r'(\w+)\s*\[\d*\]', r'\1 *', p_type_clean)

            words = p_type_clean.split()
            # 检查最后一个词是否像一个变量名 (不是类型关键字或修饰符)
            if len(words) > 1 and words[-1] not in ['*', '&', 'const', 'volatile', 'struct', 'enum', 'union', 'unsigned', 'signed', 'long', 'short', 'int', 'char']:
                params_with_names.append(p_type_clean)
            else:
                params_with_names.append(f"{p_type_clean} arg{i}")

        named_params_str = ", ".join(params_with_names)
    else:
        named_params_str = "void"
    # --- 修正结束 ---

    signature_with_names = f"{return_type} {func_name}({named_params_str})"

    body = "{\n"
    is_void_return = any(s in return_type.split() for s in ['void', 'VOID'])

    if 'noreturn' not in return_type and not is_void_return:
        default_return = get_default_return_value(return_type)
        if default_return is not None:
            body += f"    return {default_return};\n"

    body += "}\n"
    return f"{signature_with_names}\n{body}"


def generate_stub_implementation(func_info):
    return_type = str(func_info.return_type)
    params = ", ".join([f"{p.type} {p.name or f'arg{i}'}" for i, p in enumerate(func_info.parameters)]) or "void"
    signature = f"{return_type} {func_info.name}({params})"
    body = "{\n"
    default_return = get_default_return_value(return_type)
    if default_return is not None:
        body += f"    return {default_return};\n"
    body += "}\n"
    return signature + "\n" + body


def find_symbol_in_headers(symbol_name, header_dirs):
    include_flags = [f"-I{d}" for d in header_dirs]
    for header_dir in header_dirs:
        if not os.path.isdir(header_dir): continue
        for root, _, files in os.walk(header_dir):
            for file in files:
                if file.endswith(".h"):
                    header_path = os.path.join(root, file)
                    command = ["clang", "-E", "-nostdinc"] + include_flags + [header_path]
                    try:
                        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                                                errors='ignore')
                        if result.returncode == 0:
                            data = parse_string(result.stdout, options=ParserOptions(language="c"))
                            for func in data.namespace.functions:
                                if func.name == symbol_name: return func
                            for var in data.namespace.variables:
                                if var.name == symbol_name: return var
                    except Exception:
                        pass
    return None


def generate_stubs_for_functions(function_names, header_dirs):
    generated_code = {}
    total = len(function_names)
    for i, name in enumerate(function_names):
        print(f"  -> 正在搜索符号 [{i + 1}/{total}]: {name} ...")
        symbol_info = find_symbol_in_headers(name, header_dirs)
        if isinstance(symbol_info, Variable):
            var_type_str = str(symbol_info.type).replace('extern ', '')
            initializer = "NULL" if "*" in var_type_str else "0"
            generated_code[name] = f"{var_type_str} {name} = {initializer};"
        elif isinstance(symbol_info, Function):
            generated_code[name] = generate_stub_implementation(symbol_info)
        else:
            print(f"    -> 警告: 未找到符号 '{name}' 的声明，生成一个通用的可变参数函数桩。")
            generated_code[name] = (f"int {name}(int dummy, ...)\n{{\n"
                                    f"    /* 通用默认实现 */\n"
                                    f"    return 0;\n"
                                    f"}}\n")
    return generated_code