from functools import reduce
import operator
import re
from scripts.chatgpt_utils import retry_query_chatgpt


def get_chatgpt_answers(chatgpt_prompt, batch_count, temperature, original_prompt):
    prompt_split = chatgpt_prompt.split("::")
    prompts = []
    explode_prompts = False

    for index, prompt in enumerate(prompt_split):
        # 去掉前缀数字
        prompt = re.sub(r"^[\d]+", "", prompt)
        prompt_count = batch_count

        # 判断下一个分段是否包含自定义数量（例如 "3A castle at night"）
        if index != len(prompt_split) - 1:
            possible_batch_count = re.search(r"^[\d]+", prompt_split[index + 1])
            if possible_batch_count is not None:
                explode_prompts = True
                prompt_count = int(possible_batch_count.group(0))

        if prompt.strip():
            prompts.append([prompt_count, prompt.strip()])

    results = []

    for prompt_count, prompt in prompts:
        # 替换 {prompt} 占位符为用户提供的原始 prompt（加引号）
        prompt = prompt.replace("{prompt}", f'"{original_prompt}"')

        try:
            chatgpt_answers = retry_query_chatgpt(prompt, prompt_count, temperature, retries=4)
        except Exception as e:
            print(f"[ERROR] Failed to get response from ChatGPT for prompt: {prompt}\nError: {e}")
            continue  # 跳过失败的 prompt

        if not results:
            results = chatgpt_answers
            continue

        if explode_prompts:
            # 笛卡尔积组合所有生成结果
            temp_results = []
            for result in results:
                for answer in chatgpt_answers:
                    separator = " " if result.endswith(",") or result.endswith(".") else ", "
                    temp_results.append(f"{result}{separator}{answer}")
            results = temp_results
        else:
            # 各自拼接（按位）
            for i in range(min(len(results), len(chatgpt_answers))):
                separator = " " if results[i].endswith(",") or results[i].endswith(".") else ", "
                results[i] += f"{separator}{chatgpt_answers[i]}"

    return results