import json
import multiprocessing
from typing import Collection, Any

import requests
from implementation import funsearch
from implementation import config
from implementation import sampler
from implementation import evaluator_accelerate
from implementation import evaluator
# from implementation import code_manipulation
import bin_packing_utils

import os

# data_set='test_eval'
# data_set_eval='test_eval'
# dataset_size='4'
# eval_dataset_size = '2'
# timeout_value='2'
# case_num='101001'
# parallel_size='2'
# case_code=data_set+'_'+timeout_value+'_'+case_num
# log_name='logs_kissat'
# time_list=[100,300,500,700,1000]
        
import yaml

# Load YAML configuration
with open('config.yaml', 'r') as file:
    conf = yaml.safe_load(file)

language = conf['language']

if language == 'cpp':
    from implementation import code_manipulation_cpp as code_manipulation
elif language == 'c':
    print('c')
    from implementation import code_manipulation_c as code_manipulation
else:
    raise ValueError("Unsupported language specified in config.yaml")

data_set = conf['data_set']
data_set_eval = conf['data_set_eval']
dataset_size = conf['dataset_size']
eval_dataset_size = conf['eval_dataset_size']
timeout_value = conf['timeout_value']
case_num = conf['case_num']
parallel_size = conf['parallel_size']
case_code=data_set+'_'+timeout_value+'_'+case_num
log_name = conf['log_name']
time_list = conf['time_list']


class LocalLLM(sampler.LLM):
    """Language model that predicts continuation of provided source code.
    """

    def __init__(self, samples_per_prompt: int, batch_inference: bool = True) -> None:
        """
        Args:
            batch_inference: Use batch inference when sample functions. The batch size equals to the samples_per_prompt.
        """
        super().__init__(samples_per_prompt)
        # url = 'http://0.0.0.0:8000/v1/completions'
        url = 'http://0.0.0.0:8000/v1/chat/completions'
        additional_prompt = conf['additional_prompt']
        extra_info = r'''

                        '''
        self._batch_inference = batch_inference
        self._url = url
        self._additional_prompt = additional_prompt
        self._trim = True

    def draw_samples(self, prompt: str,count_list,current_index) -> Collection[str]:
        """Returns multiple predicted continuations of `prompt`."""
        all_samples = []
        if self._batch_inference:
            response = self._do_request(prompt,count_list,current_index)
            for res in response:
                all_samples.append(res)
        else:
            for _ in range(self._samples_per_prompt):
                response = self._do_request(prompt,count_list,current_index)
                all_samples.append(response)
        # print(all_samples)
        return all_samples

    def _do_request(self, content: str,count_list,current_index) -> str:
        import re
        # import pdb;pdb.set_trace()
        content = '\n'.join([self._additional_prompt[current_index],content])
        # content = '\n'.join([content, 'Your task is to create the optimized restarting_v* function based on the guidelines above. Remember, only the C++ function code is needed.'])
        content = '\n'.join([content, 'Do not include exceptional interruptions.'])
        content = '\n'.join([content, 'Please give the optimized code at the begining of your respond with no specification ahead.'])
        # content = '\n'.join([content, 'Score stands for the amount of instences that are successfully solved within '+timeout_value+'s, you need to try to maximum this value.'])
        # content = '\n'.join([content, 'This Dict is provided for reference: '+str(count_list)])
        # content = '\n'.join([content, 'In this Dict, the key represents time in seconds, and the value represents the number of instances successfully executed in the corresponding time.'])
        
        JSONfile='JSONfile/'+case_code+'.json'
        if not os.path.exists(JSONfile):
            with open(JSONfile, 'w') as outfile:
                data = []
        else:
            with open(JSONfile, 'r') as infile:
                try:
                # 尝试加载JSON数据
                    data = json.load(infile)
                except json.JSONDecodeError:
            # 如果文件为空或不是有效的JSON格式，初始化为空数组
                    data = []    # 文件存在，打开文件        
 
        new_record = {'id': len(data) + 1, 'prompt': content, 'response': None}


        # 随机生成session_id
        session_id = case_num+str(len(data) + 1)
        
        while True:
            try:
                # --------------api implement pandalla.ai------------------------
                from openai import OpenAI
                client = OpenAI( 
                    api_key="sk-6bJMXy2sw78gNH4keFB321tMp2FyKCdDWhEs64O0AH0d9bCD", 
                    base_url="https://api.pandalla.ai/v1", 
                )
                completion = client.chat.completions.create(
                  model="qwen3-8b",
                  messages=[
                    {"role": "system", "content": "You are a helpful assistant that specializes in C++/C code optimization for SAT solvers."},
                    {"role": "user", "content": content}
                  ]
                )
                
                print("Completion result:", completion.choices[0].message.content)
                response = completion.choices[0].message.content #给model发送prompt
                # --------------api implement pandalla.ai------------------------


                new_record['response'] = response

                data.append(new_record)

                with open(JSONfile, 'w') as outfile:
                    json.dump(data, outfile, indent=4)



                # import pdb;pdb.set_trace()
                print('------------old------------')
                print(content)#print(response.json()['choices'][0]['message']['content'])
                # import pdb;pdb.set_trace()
                print('------------new------------')
                print(response)
                # import pdb;pdb.set_trace()
                
                # response = response.json()['choices'][0]['text']
                # response = response.json()['choices'][0]['message']['content']
                # response = json.loads(response.json())['choices'][0]['message']['content']
                # response = tokenizer.decode(outputs[0], skip_special_tokens=True)
                return response
                
            except Exception as e:
                print(f"An error occurred: {e}")
                continue


class Sandbox(evaluator.Sandbox):
    """Sandbox for executing generated code. Implemented by RZ.

    RZ: Sandbox returns the 'score' of the program and:
    1) avoids the generated code to be harmful (accessing the internet, take up too much RAM).
    2) stops the execution of the code in time (avoid endless loop).
    """

    def __init__(self, verbose=False, numba_accelerate=True):
        """
        Args:
            verbose         : Print evaluate information.
            numba_accelerate: Use numba to accelerate the evaluation. It should be noted that not all numpy functions
                              support numba acceleration, such as np.piecewise().
        """
        self._verbose = verbose
        self._numba_accelerate = numba_accelerate
    def _compile_and_run_function(self, program, function_to_run, function_to_evolve, numba_accelerate,score_list_score,
                                #   exec_size,
                                  score_list:evaluator.ScoreList,init=False):
        try:
            
            import json
            import os
            
            import subprocess
            
            script_path = os.path.expanduser(conf['script_path'])
            # 使用修正后的绝对路径
            data_path = "/home/whl/SolSearch/dataset/" + data_set
            data_path_eval = "/home/whl/SolSearch/dataset/" + data_set_eval

            command_run = []
            if(init):  
                command_run = [
                script_path,
                data_path_eval,
                timeout_value, 
                parallel_size,
                dataset_size
                # exec_size  
            ]
            else:
                command_run = [
                script_path,
                data_path,
                timeout_value, 
                parallel_size,
                eval_dataset_size
                # exec_size  
            ]

            import re
            # 运行命令
            # subprocess.run(command_make, capture_output=True, text=True, check=True)
            out = subprocess.run(command_run, capture_output=True, text=True, check=True)
            flag = out.returncode
            # result = float(result.stdout)
            par2_search = re.search(r"AVGtime: (-\d+(\.+\d+)?)", out.stdout)
            if par2_search:
                par2 = float(par2_search.group(1))
                print("par2:", par2)
            else:
                par2 = 0.0
                print("par2: Not found")

            successcnt_search = re.search(r"SUCCESScount: (\d+)", out.stdout)
            if successcnt_search:
                successcnt = int(successcnt_search.group(1))
                print("successcnt:", successcnt)
            else:
                successcnt = 0
                print("successcnt: Not found")


            count_list={}
            for i in time_list:#,400,500,700,1000]:
                value_search = re.search(str(i)+r"Scount: (\d+)", out.stdout)
                if value_search:
                    value = int(value_search.group(1))
                    count_list[i] = value
                else:
                    count_list[i] = 0

            print(count_list)

            # 修正路径前缀
            prefix1 = '/home/whl/SolSearch/dataset/' + data_set + '/'
            prefix2 = '/home/whl/SolSearch/dataset/' + data_set_eval + '/'

            # 正则表达式模式，用于匹配 TASK、其后到 RUNtime 之前的内容和 RESULT
            pattern = r'\[TASK(\d+)\](.*?)\[RUNtime\].*?\[RESULT\](SATISFIABLE|UNSATISFIABLE|UNKNOWN)'

            # 查找所有匹配的内容
            matches = re.findall(pattern, out.stdout, re.DOTALL)
            score_list_score={}
            # 将匹配结果存储到字典中
            for match in matches:
                task_number = f'TASK{match[0]}'
                task_content = match[1].strip()
                task_result = 0 if match[2]=='UNKNOWN' else 1
                # 去掉前缀字符串
                if task_content.startswith(prefix1):
                    task_content = task_content[len(prefix1):]
                elif task_content.startswith(prefix2):
                    task_content = task_content[len(prefix2):]

                score_list_score[task_content] = task_result

            # 打印结果字典
            print('score_list_score: ')
            for scorel in score_list_score.items():
                print(scorel)

            # 初次运行更新分数list和successcnt
            if(init):    
                score_list.update_all_score(score_list_score)
                score_list.update_successcnt(successcnt)
            
            # 计算当前得分是否更高
            cal=score_list.cal_cur_score(score_list_score)
            print('cal: ',cal)
            if cal:
                # 是则运行整个set比较successcnt
                command_run_eval = [
                script_path,
                data_path_eval,
                timeout_value, 
                parallel_size,
                dataset_size
                ]
                import re
                out_eval = subprocess.run(command_run_eval, capture_output=True, text=True, check=True)
                successcnt_eval_search = re.search(r"SUCCESScount: (\d+)", out_eval.stdout)
                if successcnt_eval_search:
                    successcnt_eval = int(successcnt_eval_search.group(1))
                    print("successcnt_eval:",successcnt_eval)
                    if successcnt_eval > score_list.successcnt:
                        matches_eval = re.findall(pattern, out_eval.stdout, re.DOTALL)
                        # 结果更好则更新列表和分数
                        score_list_score_eval={}
                        # 将匹配结果存储到字典中
                        for match in matches_eval:
                            task_number = f'TASK{match[0]}'
                            task_content = match[1].strip()
                            task_result = 0 if match[2]=='UNKNOWN' else 1
                            # 去掉前缀字符串
                            if task_content.startswith(prefix1):
                                task_content = task_content[len(prefix1):]
                            elif task_content.startswith(prefix2):
                                task_content = task_content[len(prefix2):]

                            score_list_score_eval[task_content] = task_result
                        
                        # 打印结果字典
                        print('score_list_score: ')
                        for scorel in score_list_score_eval.items():
                            print(scorel)

                        score_list.update_cur_score(score_list_score_eval)

            # 给出最后的分数        
            result=score_list.successcnt
            print('result: ',result)

            if flag == 0:
                return result,True, count_list
            else:
                return None, False, count_list
        except subprocess.CalledProcessError as e:
            print(f"Error executing script: {e}")
            print(f"Stdout: {e.stdout}")
            print(f"Stderr: {e.stderr}")
            return None, False, {}
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
            return None, False, {}

    def run(
            self,
            program: str,
            function_to_run: str,  # RZ: refers to the name of the function to run (e.g., 'evaluate')
            function_to_evolve: str,  # RZ: accelerate the code by decorating @numba.jit() on function_to_evolve.
            inputs: Any,  # refers to the dataset
            test_input: str,  # refers to the current instance
            timeout_seconds: int,
            score_list_score: dict,
            # exec_size:int,
            score_list:evaluator.ScoreList,
            init=False,
            **kwargs  # RZ: add this
    ) -> tuple[Any, bool]:
        """Returns `function_to_run(test_input)` and whether execution succeeded.

        RZ: If the generated code (generated by LLM) is executed successfully,
        the output of this function is the score of a given program.
        RZ: PLEASE NOTE THAT this SandBox is only designed for bin-packing problem.
        """
        count_list={}
        isok, result, count_list = self._compile_and_run_function(program, function_to_run, function_to_evolve, self._numba_accelerate,score_list_score,
                                                                #   exec_size,
                                                                  score_list,init)
        

        results = isok,result, count_list
        
        if self._verbose:
            print(f'================= Evaluated Program =================')
            program_: code_manipulation.Program = code_manipulation.text_to_program(text=program)
            func_to_evolve_: str = kwargs.get('func_to_evolve', 'Internal::restarting')
            function_: code_manipulation.Function = program_.get_function(func_to_evolve_)
            function_: str = str(function_).strip('\n')
            print(f'{function_}')
            print(f'-----------------------------------------------------')
            print(f'Score: {str(results)}')
            print(f'=====================================================')
            print(f'\n\n')

        return results

specifications = conf['specifications']

if __name__ == '__main__':
    class_config = config.ClassConfig(llm_class=LocalLLM, sandbox_class=Sandbox)
    config = config.Config(samples_per_prompt=4)

    bin_packing_or3 = {'OR3': bin_packing_utils.datasets['OR3']}
    global_max_sample_num = 400  # if it is set to None, funsearch will execute an endless loop
    funsearch.main(
        specifications=specifications,
        inputs=bin_packing_or3,
        config=config,
        max_sample_nums=global_max_sample_num,
        class_config=class_config,
        log_dir= log_name+'/funsearch_local_llm_'+case_code,
    )
