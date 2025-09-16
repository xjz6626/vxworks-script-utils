# script/error_logger.py

import csv
import os


def get_source_code_line(file_path, line_number):
    """
    打开指定文件并读取特定行的代码。
    """
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            # linecache might be more efficient, but this is more robust
            for i, line in enumerate(f):
                if i + 1 == line_number:
                    return line.strip()
    except FileNotFoundError:
        return f"// 源文件未找到: {file_path}"
    except Exception as e:
        return f"// 读取文件时出错: {e}"
    return "// 未找到指定行"


def log_missing_functions_to_csv(error_details, csv_path):
    """
    将函数缺失的错误信息记录到指定的 CSV 文件中。

    Args:
        error_details (list): 从编译器解析出的错误详情列表。
                              每个元素是一个字典，包含 'file', 'line', 'message', 'function'。
        csv_path (str): 输出的 CSV 文件路径。
    """
    if not error_details:
        return

    # 检查文件是否存在以决定是否写入表头
    file_exists = os.path.isfile(csv_path)

    try:
        with open(csv_path, 'a', newline='', encoding='utf-8-sig') as csvfile:
            # 定义CSV文件的字段
            fieldnames = [
                '错误信息字符串',
                '源程序文件名',
                '源程序代码行',
                '源程序代码字符串',
                '错误类型标签'
            ]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            if not file_exists:
                writer.writeheader()  # 如果文件是新创建的，则写入表头

            # 遍历所有捕获到的错误
            for error in error_details:
                source_file = error.get('file', 'N/A')
                line_num = error.get('line', 'N/A')

                # 获取源程序代码字符串
                source_code = "N/A (链接器错误，无具体代码行)"
                if source_file != 'N/A' and line_num != 'N/A':
                    source_code = get_source_code_line(source_file, line_num)

                # 准备写入行的数据
                row_data = {
                    '错误信息字符串': error.get('message', 'N/A'),
                    '源程序文件名': os.path.basename(source_file),
                    '源程序代码行': line_num,
                    '源程序代码字符串': source_code,
                    '错误类型标签': '硬件函数依赖'
                }
                writer.writerow(row_data)

        print(f"--- [LOGGING] 已将 {len(error_details)} 条函数缺失错误记录到 {csv_path}")

    except IOError as e:
        print(f"错误: 无法写入CSV文件: {e}")
    except Exception as e:
        print(f"记录日志时发生未知错误: {e}")