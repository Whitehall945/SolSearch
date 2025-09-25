#!/bin/bash

# 检查参数数量
if [ "$#" -ne 4 ]; then
  echo "Usage: $0 <folder_path> <timeout_value> <parallel_size> <datasat_size>" >&2
  exit 1
fi
# 你的 Conda 初始化脚本路径
source /home/whl/miniconda3/etc/profile.d/conda.sh

# 激活你的 Conda 环境
conda activate funsat
# 切换到 z3 的 build 目录
cd /home/whl/SolSearch/implementation/z3/build

# 重新编译Z3以应用新的函数修改
echo "Re-compiling Z3..."
make -j20
make_exit_status=$?

# 如果 make 命令失败，则输出错误信息并终止脚本执行
if [ $make_exit_status -ne 0 ]; then
  echo "Error: make command failed. Exiting script." >&2
  exit 1
fi
echo "Compilation successful."

# 在开始处理之前删除旧的results.txt文件
# 注意：我们不再切换回 temp 目录，直接在这里操作
rm -f ../temp/results.txt

STARTtime=$(date +%s.%N)

# 从命令行参数获取超时时间和文件夹路径
folder_path=$1
timeout_value=$2
parallel_size=$3
datasat_size=$4

# 随机读取目录中的 .cnf 文件
file_names=$(find "$folder_path" -type f -name "*.cnf" | shuf | head -n ${datasat_size})
counter=0
total_time=0
timeout_count=0
normal_count=0
excep_count=0

declare -A run_times
declare -A sat_status_s

# 这个函数用于处理单个任务
process_task() {
  local file_name=$1
  # --- 关键修正：定义我们刚刚编译好的Z3可执行文件的绝对路径 ---
  local z3_executable="/home/whl/SolSearch/implementation/z3/build/z3"
  
  # 检查可执行文件是否存在
  if [ ! -f "$z3_executable" ]; then
      echo "Z3 executable not found at $z3_executable"
      # 记录错误并退出
      echo "$file_name 0.0 1 UNKNOWN" >> ../temp/results.txt
      return
  fi

  start_time=$(date +%s.%N)
  
  # --- 关键修正：直接调用C++编译产物，而不是Python脚本 ---
  output=$(timeout ${timeout_value}s "$z3_executable" "$file_name")
  
  exit_status=$?
  end_time=$(date +%s.%N)
  execution_time=$(awk "BEGIN {print $end_time - $start_time}")
  
  # 判断输出中是否包含特定字符串并记录
  if [[ "$output" == "sat" ]]; then # Z3命令行直接输出 sat 或 unsat
    sat_status="SATISFIABLE"
  elif [[ "$output" == "unsat" ]]; then
    sat_status="UNSATISFIABLE"
  else
    sat_status="UNKNOWN"
  fi
  
  # 记录到results.txt
  echo "$file_name $execution_time $exit_status $sat_status" >> ../temp/results.txt
}

export -f process_task
export folder_path

# 并发处理每个文件
echo "Running evaluation on $datasat_size instances..."
while read -r file_name; do
  counter=$((counter + 1))
  process_task "$file_name" &
  if (( counter % parallel_size == 0 )); then
    wait # 等待这一批次的任务完成
  fi
done <<< "$file_names"
wait # 确保所有后台任务都已完成

# 处理结果
while IFS= read -r line; do
  read -r file_name execution_time exit_status sat_status <<< "$line"
  exit_status_s["$file_name"]=$exit_status
  sat_status_s["$file_name"]=$sat_status
  if [ "$sat_status" == "UNKNOWN" ]; then
    timeout_count=$((timeout_count + 1))
    run_times["$file_name"]=$((timeout_value * 2))
    total_time=$(awk "BEGIN {print $total_time + $((timeout_value * 2))}")
  else
    normal_count=$((normal_count + 1))
    run_times["$file_name"]=$execution_time
    total_time=$(awk "BEGIN {print $total_time + $execution_time}")
  fi
done < ../temp/results.txt

if [ $counter -gt 0 ]; then
    average_time=$(awk "BEGIN {print $total_time / $counter}")
else
    average_time=0
fi


# 输出结果
counter=0
printf "\n"
echo "ALLtimes:"
for file_name in "${!run_times[@]}"; do
  counter=$((counter + 1))
  printf "[TASK%03d]%s\n" "$counter" "$file_name"
  if [ "${sat_status_s[$file_name]}" == "UNKNOWN" ]; then
    echo "[RUNtime][TIMEOUT]${run_times[$file_name]} s"
  else
    echo "[RUNtime]${run_times[$file_name]} s"
  fi
  echo "[RESULT]${sat_status_s[$file_name]}"
  printf "\n"
done
echo "TOTALtime: $total_time s"
echo "AVGtime: -$average_time s"
echo "TIMEOUTcount: $timeout_count"
echo "SUCCESScount: $normal_count"
echo "INTERRUPTcount: $excep_count"

# 统计不同时间范围内的任务数量
count_100s=0
count_300s=0
count_500s=0
count_700s=0
count_1000s=0
count_1500s=0

for file_name in "${!run_times[@]}"; do
  execution_time=${run_times[$file_name]}
  if [ $(echo "$execution_time <= 100" | bc) -eq 1 ]; then
    count_100s=$((count_100s + 1))
  fi
  if [ $(echo "$execution_time <= 300" | bc) -eq 1 ]; then
    count_300s=$((count_300s + 1))
  fi
  if [ $(echo "$execution_time <= 500" | bc) -eq 1 ]; then
    count_500s=$((count_500s + 1))
  fi
  if [ $(echo "$execution_time <= 700" | bc) -eq 1 ]; then
    count_700s=$((count_700s + 1))
  fi
  if [ $(echo "$execution_time <= 1000" | bc) -eq 1 ]; then
    count_1000s=$((count_1000s + 1))
  fi
  if [ $(echo "$execution_time <= 1500" | bc) -eq 1 ]; then
    count_1500s=$((count_1500s + 1))
  fi
done

echo "100Scount: $count_100s"
echo "300Scount: $count_300s"
echo "500Scount: $count_500s"
echo "700Scount: $count_700s"
echo "1000Scount: $count_1000s"
echo "1500Scount: $count_1500s"

ENDtime=$(date +%s.%N)
script_execution_time=$(awk "BEGIN {print $ENDtime - $STARTtime}")
echo "Finish in $script_execution_time s"