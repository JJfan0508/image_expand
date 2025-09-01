import re
import json
import os
import math
from volcenginesdkarkruntime import Ark

class ImageExpandCalculatorNode:
    """
    自然语言扩图参数计算节点
    支持固定比例的数学计算和非固定比例的LLM判断
    """
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "width_original": ("INT", {
                    "default": 1024, 
                    "min": 1, 
                    "max": 8192,
                    "step": 1,
                    "display": "number"
                }),
                "height_original": ("INT", {
                    "default": 1024, 
                    "min": 1, 
                    "max": 8192,
                    "step": 1,
                    "display": "number"
                }),
                "expand_requirement": ("STRING", {
                    "multiline": True,
                    "default": "扩成16:9",
                    "display": "text"
                }),
            }
        }
    
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("expand_ratios",)
    FUNCTION = "calculate_expand_ratios"
    CATEGORY = "image/processing"
    OUTPUT_NODE = True

    def __init__(self):
        # 初始化豆包API客户端
        self.ark_client = None
        self._init_ark_client()
        
    def _init_ark_client(self):
        """初始化豆包API客户端"""
        try:
            api_key = "340cb008-0a34-494f-bf78-eacbe0327298"
            self.ark_client = Ark(
                base_url="https://ark-cn-beijing.bytedance.net/api/v3",
                api_key=api_key,
            )
        except Exception as e:
            print(f"豆包API初始化失败: {e}")
            self.ark_client = None

    def _judge_ratio_type(self, width_original, height_original, requirement):
        """
        使用LLM判断是否为固定比例要求
        返回: (is_fixed_ratio: bool, parsed_ratio: tuple or None)
        """
        if not self.ark_client:
            return False, None
            
        judge_prompt = f"""你需要根据用户提供的三个输入信息，判断用户的扩图需求是否为 "扩到固定比例"，并按指定格式输出结果。以下是具体任务说明：

任务定义

输入信息：
输入 1：原图的宽（数值）
输入 2：原图的高（数值）
输入 3：用户扩图要求（自然语言描述，如 "扩到 16:9""扩到宽 800 高 600" 等）

输出要求：
按顺序输出四个内容，用英文逗号分隔：

输入 1（原图宽）
输入 2（原图高）
输入 3（用户扩图要求，原文照抄）
标志位（0 或 1）：
标志位 = 0：用户需求是 "扩到固定比例"（即扩图要求中明确包含 "比例""宽高比" 或 "x:y""x 比 y" 格式的宽高比例信息，如 "扩到 16:9""调整为 4 比 3 的比例" 等）
标志位 = 1：用户需求是 "扩到非固定比例"（即扩图要求中无上述固定比例信息，仅包含具体像素尺寸、模糊扩图要求等，如 "扩到宽 800 高 600""放大图片""高度调整为 1080 像素" 等）

判断规则

优先识别 "固定比例" 信号：若用户扩图要求中出现 "比例""宽高比" 字样，或包含 "x:y"（x、y 为数字，如 16:9、3:2）、"x 比 y"（如 4 比 3、1 比 1）格式，或明确提及"正方形"，直接判定为固定比例（标志位 0）。
非固定比例场景：无上述固定比例信息，仅提及具体像素（如 "宽 xxx 高 yyy""xxx 像素"）、模糊扩图（如 "扩图""放大一点"）等，判定为非固定比例（标志位 1）。

请严格按上述规则处理输入，输出符合格式要求的结果。

现在请判断：
输入 1：{width_original}
输入 2：{height_original}  
输入 3：{requirement}

请直接输出逗号分隔的结果，不要包含任何其他文字。"""

        try:
            response = self.ark_client.chat.completions.create(
                model="doubao-seed-1-6-250615",
                messages=[
                    {
                        "role": "user",
                        "content": judge_prompt
                    }
                ],
                extra_headers={'x-is-encrypted': 'true'},
                temperature=0.1,
                top_p=0.7,
                max_tokens=512,
            )
            
            content = response.choices[0].message.content.strip()
            print(f"LLM判断结果: {content}")
            
            # 解析逗号分隔的输出
            parts = content.split(',')
            if len(parts) >= 4:
                flag = parts[3].strip()
                is_fixed = (flag == '0')
                
                if is_fixed:
                    # 如果是固定比例，尝试从要求中提取比例
                    ratio = self._extract_ratio_from_requirement(requirement)
                    return True, ratio
                else:
                    return False, None
            
            # 如果解析失败，默认为非固定比例
            return False, None
            
        except Exception as e:
            print(f"LLM判断失败: {e}")
            return False, None

    def _extract_ratio_from_requirement(self, requirement):
        """
        从要求中提取具体的比例值
        """
        requirement = requirement.strip().lower()
        
        # 正方形的特殊处理
        if any(keyword in requirement for keyword in ['正方形', '1:1', '1：1', '1-1', '1/1']):
            return (1, 1)
        
        # 比例格式匹配 - 优先匹配明确的数字比例
        ratio_patterns = [
            r'(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)',           # x:y 或 x：y
            r'(\d+(?:\.\d+)?)\s*[-—]\s*(\d+(?:\.\d+)?)',            # x-y
            r'(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)',              # x/y
            r'(\d+(?:\.\d+)?)\s*比\s*(\d+(?:\.\d+)?)',             # x比y
            r'(\d+(?:\.\d+)?)\s+比\s+(\d+(?:\.\d+)?)',             # x 比 y (空格)
            r'为\s*(\d+(?:\.\d+)?)\s*比\s*(\d+(?:\.\d+)?)',        # 为x比y
            r'(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)',                  # x y (空格分隔，最后匹配以避免误识别)
        ]
        
        # 先尝试匹配数字比例
        for pattern in ratio_patterns:
            match = re.search(pattern, requirement)
            if match:
                try:
                    a = float(match.group(1))
                    b = float(match.group(2))
                    if a > 0 and b > 0:
                        print(f"提取到比例: {a}:{b} (从 '{requirement}')")
                        return (a, b)
                except ValueError:
                    continue
        
        # 如果没有找到明确的数字比例，检查是否有文字描述的比例
        text_ratios = {
            '十六比九': (16, 9),
            '九比十六': (9, 16),
            '四比三': (4, 3),
            '三比四': (3, 4),
            '二比一': (2, 1),
            '一比一': (1, 1),
        }
        
        for text, ratio in text_ratios.items():
            if text in requirement:
                print(f"提取到文字比例: {ratio} (从 '{requirement}')")
                return ratio
                
        print(f"未找到明确比例，使用默认16:9 (从 '{requirement}')")
        return (16, 9)  # 默认比例

    def _calculate_fixed_ratio(self, w_original, h_original, target_ratio):
        """
        计算固定比例的扩图参数
        """
        a, b = target_ratio
        
        # 计算目标尺寸
        if a > b:  # 横向比例
            w_target = h_original * (a / b)
            h_target = h_original
        elif a < b:  # 纵向比例
            w_target = w_original
            h_target = w_original * (b / a)
        else:  # 正方形 a == b
            max_side = max(w_original, h_original)
            w_target = max_side
            h_target = max_side
        
        # 四舍五入到整数像素
        w_target = round(w_target)
        h_target = round(h_target)
        
        # 计算扩展量
        width_expand = w_target - w_original
        height_expand = h_target - h_original
        
        # 对称分配扩展量
        if width_expand > 0:
            left_pixels = width_expand // 2
            right_pixels = width_expand - left_pixels
        else:
            left_pixels = right_pixels = 0
            
        if height_expand > 0:
            top_pixels = height_expand // 2
            bottom_pixels = height_expand - top_pixels
        else:
            top_pixels = bottom_pixels = 0
        
        # 转换为比例
        top_ratio = round(top_pixels / h_original, 3)
        bottom_ratio = round(bottom_pixels / h_original, 3)
        left_ratio = round(left_pixels / w_original, 3)
        right_ratio = round(right_pixels / w_original, 3)
        
        return {
            "top": top_ratio,
            "bottom": bottom_ratio,
            "left": left_ratio,
            "right": right_ratio
        }

    def _call_llm_for_complex_requirement(self, w_original, h_original, requirement):
        """
        调用豆包LLM处理复杂的扩图要求
        """
        if not self.ark_client:
            return {"top": 0.000, "bottom": 0.000, "left": 0.000, "right": 0.000}
        
        # 构建完整的PE提示词
        pe_prompt = f"""你是一个"自然语言扩图参数计算工具"，需根据用户提供的**原图片宽高（像素）**和**自然语言扩图要求**，计算并输出图片在四个方向的扩展比例。

### 输入参数说明
- **输入1（W原）**：原图片宽度（像素，正整数），记为`W`
- **输入2（H原）**：原图片高度（像素，正整数），记为`H`
- **输入3（扩图要求）**：用户的自然语言扩图指令，支持以下类型：
  - 相对比例："左侧扩20%""上下各扩0.3"
  - 增量倍数："右侧增加1倍宽度""顶部增加2倍高度"  
  - 模糊量词："往左扩一点""底部扩较多"
  - **不支持**：绝对像素值（如"扩100px"）或物理单位（如"扩5cm"）

### 核心计算规则

#### 1. 扩展比例定义
输出的四个方向扩展比例为**相对于原图片尺寸的比例值**（浮点数，保留3位小数）：
- `top`：顶部扩展高度 ÷ H原
- `bottom`：底部扩展高度 ÷ H原  
- `left`：左侧扩展宽度 ÷ W原
- `right`：右侧扩展宽度 ÷ W原

#### 2. 计算流程
1. **解析需求** → 确定各方向需要扩展的像素数
2. **像素取整** → 将计算结果四舍五入为整数像素
3. **转换比例** → 扩展像素 ÷ 原尺寸，保留3位小数

#### 3. 指令解析规则

##### （1）模糊量词映射
| 模糊量词 | 默认比例 | 示例 |
|---------|---------|------|
| 一点/少量/些许 | 0.08（8%） | "往左扩一点" → left=0.080 |
| 一些/适量/中等 | 0.15（15%） | "顶部扩一些" → top=0.150 |
| 较多/不少 | 0.25（25%） | "底部扩较多" → bottom=0.250 |
| 大量/很多 | 0.40（40%） | "右侧扩很多" → right=0.400 |

##### （2）增量倍数
"[方向]增加N倍[宽度/高度]" = 该方向扩展N个原尺寸
- 例："右侧增加1倍宽度" → 右侧扩展W像素 → right=1.000
- 例："顶部增加0.5倍高度" → 顶部扩展0.5H像素 → top=0.500

##### （3）优先级规则
当出现冲突时：明确数值 > 增量倍数 > 模糊量词 > 默认值

### 输出格式
严格输出JSON格式，所有值保留3位小数：
```json
{{
    "top": 0.000,
    "bottom": 0.000,
    "left": 0.000,
    "right": 0.000
}}
```

现在请根据以下信息计算扩图参数：
- 原图宽度：{w_original}像素
- 原图高度：{h_original}像素  
- 扩图要求：{requirement}

请直接输出JSON格式的结果，不要包含任何其他文字。"""

        try:
            response = self.ark_client.chat.completions.create(
                model="doubao-seed-1-6-250615",
                messages=[
                    {
                        "role": "user",
                        "content": pe_prompt
                    }
                ],
                extra_headers={'x-is-encrypted': 'true'},
                temperature=0.1,
                top_p=0.7,
                max_tokens=1024,
            )
            
            # 提取响应内容
            content = response.choices[0].message.content.strip()
            
            # 尝试解析JSON
            try:
                # 提取JSON部分
                json_match = re.search(r'\{[^{}]*\}', content)
                if json_match:
                    json_str = json_match.group()
                    result = json.loads(json_str)
                    
                    # 验证格式
                    required_keys = ['top', 'bottom', 'left', 'right']
                    if all(key in result for key in required_keys):
                        return result
                        
            except json.JSONDecodeError:
                pass
                
            # 如果解析失败，返回默认值
            print(f"LLM响应解析失败: {content}")
            return {"top": 0.000, "bottom": 0.000, "left": 0.000, "right": 0.000}
            
        except Exception as e:
            print(f"豆包API调用失败: {e}")
            return {"top": 0.000, "bottom": 0.000, "left": 0.000, "right": 0.000}

    def calculate_expand_ratios(self, width_original, height_original, expand_requirement):
        """
        主计算函数
        """
        # 首先使用LLM判断是否为固定比例
        is_fixed, ratio = self._judge_ratio_type(width_original, height_original, expand_requirement)
        
        if is_fixed:
            # 使用数学计算
            print(f"LLM判断为固定比例: {ratio}, 使用数学计算")
            result = self._calculate_fixed_ratio(width_original, height_original, ratio)
        else:
            # 使用LLM进行复杂计算
            print(f"LLM判断为非固定比例: {expand_requirement}, 调用扩图计算LLM")
            result = self._call_llm_for_complex_requirement(width_original, height_original, expand_requirement)
        
        # 转换为JSON字符串输出
        return (json.dumps(result, ensure_ascii=False, indent=2),)

# 节点注册
NODE_CLASS_MAPPINGS = {
    "ImageExpandCalculator": ImageExpandCalculatorNode
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "ImageExpandCalculator": "自然语言扩图参数计算"
}
