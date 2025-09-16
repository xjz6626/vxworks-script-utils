import os
import subprocess
import argparse


def compile_c_file_in_dir(c_file_path: str, output_dir: str, extra_flags: list):
    """编译单个C文件并把可执行文件放到指定目录"""
    base_name = os.path.basename(c_file_path)
    executable_name = os.path.splitext(base_name)[0]
    output_path = os.path.join(output_dir, executable_name)

    # 构建命令，可以加入额外的编译参数，如 -Wall
    compile_command = ['clang'] + extra_flags + [c_file_path, '-o', output_path]

    print(f"▶️  正在编译: {c_file_path}")

    try:
        result = subprocess.run(
            compile_command,
            check=True,
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        print(f"✅ 成功 -> {output_path}")
    except subprocess.CalledProcessError as e:
        print(f"❌ 编译失败: {c_file_path}")
        print(e.stderr)


def main():
    # 使用 argparse 模块来处理命令行参数，让脚本更专业
    parser = argparse.ArgumentParser(description="使用 clang 自动编译目录下的 C 文件。")
    parser.add_argument("source_dir", help="包含 C 源文件的目录。")
    parser.add_argument("-o", "--output", default="bin", help="存放可执行文件的输出目录 (默认为 'bin')。")
    parser.add_argument("-w", "--wall", action="store_true", help="启用 '-Wall' 编译警告。")
    parser.add_argument("-g", "--debug", action="store_true", help="启用 '-g' 调试信息。")

    args = parser.parse_args()

    source_directory = args.source_dir
    output_directory = args.output

    if not os.path.isdir(source_directory):
        print(f"错误: 目录 '{source_directory}' 不存在。")
        return

    # 如果输出目录不存在，则创建它
    os.makedirs(output_directory, exist_ok=True)

    # 收集额外的编译参数
    clang_flags = []
    if args.wall:
        clang_flags.append("-Wall")
    if args.debug:
        clang_flags.append("-g")

    print(f"--- 开始编译目录 '{source_directory}' ---")
    print(f"--- 输出到目录 '{output_directory}' ---")

    # 遍历目录
    found_c_files = False
    for root, _, files in os.walk(source_directory):
        for file in files:
            if file.endswith('.c'):
                found_c_files = True
                file_path = os.path.join(root, file)
                compile_c_file_in_dir(file_path, output_directory, clang_flags)

    if not found_c_files:
        print("未在指定目录中找到任何 .c 文件。")


if __name__ == "__main__":
    main()