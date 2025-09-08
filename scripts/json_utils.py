# json_utils.py

import json5


def try_parse_json(input_text):
    try:
        # 提取第一个有效 JSON 区块
        start_index = input_text.find('[')
        end_index = input_text.rfind(']')
        if start_index == -1 or end_index == -1:
            raise ValueError("No JSON array found in input.")

        json_string = input_text[start_index:end_index + 1]
        json_string = json_string.replace('}{', '},{').replace(']["', '],["')

        try:
            json_object = json5.loads(json_string)
        except Exception as e:
            print(f"First parse failed: {e}")
            json_string = f"[{json_string}]"
            json_object = json5.loads(json_string)

        return json_object

    except Exception as e:
        print(f"JSON parsing error: {e}")
        return None


def flatten_json_structure(json_array):
    # 如果已经是字符串列表，直接返回
    if isinstance(json_array, list) and all(isinstance(item, str) for item in json_array):
        return json_array

    if isinstance(json_array, list) and len(json_array) == 1 and not isinstance(json_array[0], str):
        return flatten_json_structure(json_array[0])

    if isinstance(json_array, dict) and len(json_array.values()) == 1 and not isinstance(list(json_array.values())[0],
                                                                                         str):
        return flatten_json_structure(list(json_array.values())[0])

    flattened_json_array = []

    if isinstance(json_array, dict):
        json_array = json_array.values()

    for json_object in json_array:
        flattened_dict = flatten_json_object(json_object)
        flattened_values = ", ".join(str(v) for v in flattened_dict.values())
        flattened_json_array.append(flattened_values)

    return flattened_json_array


def flatten_json_object(json_object):
    result = {}

    def flatten(obj, name=''):
        if isinstance(obj, dict):
            for key in obj:
                flatten(obj[key], f"{name}{key}_")
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                flatten(item, f"{name}{i}_")
        else:
            result[name[:-1]] = obj

    flatten(json_object)
    return result
