import re
import openai
from modules import shared  # 读取网页设置的接口
from scripts.json_utils import flatten_json_structure, try_parse_json

# 从网页设置中读取 OpenAI API 密钥
openai.api_key = shared.opts.data.get("chatgpt_utilities_api_key", "")

def retry_query_chatgpt(messages, count, temperature, retries):
    chatgpt_answers = []

    for i in range(retries):
        try:
            is_last_retry = i == retries - 1 and retries > 1
            chatgpt_answers = query_chatgpt(messages, count, temperature, is_last_retry)

            if len(chatgpt_answers) == count:
                return chatgpt_answers
        except Exception as e:
            if i == retries - 1:
                raise e

            print(f"ChatGPT query failed. Retrying... Error: {e}")

        temperature = max(0.5, temperature - 0.3)

    raise Exception(
        f"ChatGPT answers do not match expected count. Got {len(chatgpt_answers)}, expected {count}."
    )


def query_chatgpt(messages, answer_count, temperature, is_last_retry=False):
    # 明确指示角色和任务目标
    system_primer = (
        "You are an AI assistant specialized in prompt engineering for text-to-image generation. "
        "Your job is to optimize prompts for industrial design rendering tasks using Stable Diffusion or similar models. "
        "If the user provides a prompt in Chinese, first translate it into English, then optimize it for clarity, composition, materials, lighting, and product design aesthetics. "
        "For industrial design, mechanical parts, engineering, or 3D object prompts, create detailed prompts that emphasize technical accuracy, precise dimensions, and engineering details."
        "When specifically requested to generate three-view technical drawings, create three separate prompts for front view, side view, and top view, each with precise technical annotations and dimensions for 3D modeling reference."
        "You must return ONLY a JSON array of exactly N optimized English prompts, where N is specified.\n"
        "Do not include any explanation, notes, or formatting outside the JSON array."
    )

    chat_primer = (
        f"Please optimize the following prompt(s) into exactly {answer_count} high-quality English prompts "
        "that are suitable for industrial product concept rendering.\n"
        "You may interpret and enhance the style, material, function, or aesthetic cues as needed.\n"
        "If the input is in Chinese, first translate it into English, then optimize it.\n"
        "Return a JSON array only. Format: [\"prompt1\", \"prompt2\", \"prompt3\", \"prompt4\"]\n"
        "Input prompt: "
    )

    messages = normalize_text_for_chat_gpt(messages.strip())
    chat_request = f"{chat_primer}{messages}"

    if is_last_retry:
        chat_request += f"\nReturn exactly {answer_count} optimized prompts in JSON array format. No other text."

    print(f"ChatGPT request:\n{chat_request}\n")

    chat_gpt_response = get_chat_completion(
        [
            to_message("system", system_primer),
            to_message("user", chat_request),
        ],
        temperature,
    )

    print("Raw ChatGPT response:", chat_gpt_response)

    result = try_parse_json(chat_gpt_response)
    if result is None or len(result) == 0:
        raise Exception(
            "Failed to parse ChatGPT response or got empty result. See raw output above."
        )

    flattened = flatten_json_structure(result)
    if not flattened:
        raise Exception("Flattened JSON structure is empty.")

    return flattened


def to_message(role, content):
    return {"role": role, "content": content}


def normalize_text_for_chat_gpt(text):
    text = re.sub(r"(\.|:|,)[\s]*\n[\s]*", r"\1 ", text)
    text = re.sub(r"[\s]*\n[\s]*", ". ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_chat_completion(messages, temperature):
    response = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=messages,
        temperature=temperature,
        max_tokens=512,
        n=1,
        request_timeout=30,
    )
    return response.choices[0].message.content
