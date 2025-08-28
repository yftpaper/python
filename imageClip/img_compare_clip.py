import base64
import math
import os
from io import BytesIO

import cv2
import numpy as np
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor


def image_to_base64(image_path, add_prefix=True):
    """
    将图片文件转换为Base64字符串
    参数:
        image_path: 图片文件路径
        add_prefix: 是否添加数据格式前缀（如data:image/png;base64,）
    返回:
        Base64编码的字符串
    """
    try:
        # 打开图片
        with Image.open(image_path) as iii:
            # 创建字节流对象
            buffered = BytesIO()
            # 获取图片格式（转换为小写）
            img_format = iii.format.lower()
            # 将图片保存到字节流
            # 对于JPEG可以指定质量参数，如quality=95
            iii.save(buffered, format=img_format)
            # 从字节流中获取字节数据
            img_bytes = buffered.getvalue()
            # 进行Base64编码
            base64_str = base64.b64encode(img_bytes).decode('utf-8')
            # 如果需要添加前缀
            if add_prefix:
                base64_str = f"data:image/{img_format};base64,{base64_str}"

            return base64_str
    except Exception as e:
        print(f"转换图片时出错: {e}")
        return None


def base64_to_image(base64_str):
    """将Base64字符串转换为PIL Image对象"""
    # 移除数据格式前缀（如"data:image/png;base64,"）
    if ',' in base64_str:
        base64_str = base64_str.split(',')[1]
    # 解码Base64字符串为字节数据
    image_bytes = base64.b64decode(base64_str)
    # 将字节数据转换为字节流
    image_stream = BytesIO(image_bytes)
    # 打开字节流为PIL Image对象
    image = Image.open(image_stream)
    # 确保图像模式兼容（处理RGBA等特殊模式）
    if image.mode in ('RGBA', 'P'):
        image = image.convert('RGB')
    return image


def extract_icon(base64_str, name, output_dir="C:\\Work\\me\\img_compare\\base\\"):
    """
    从照片中提取具有白色背景和橙色图案的图标（修复FLANN匹配错误）
    """
    os.makedirs(output_dir, exist_ok=True)

    if base64_str.startswith('data:image'):
        base64_str = base64_str.split(',')[1]
    img_bytes = base64.b64decode(base64_str)
    _pi = Image.open(BytesIO(img_bytes))
    # 读取图像
    photo = cv2.cvtColor(np.array(_pi), cv2.COLOR_RGB2HSV)

    # 定义颜色范围（可根据实际图标调整）
    lower_orange = np.array([10, 100, 100])
    upper_orange = np.array([25, 255, 255])
    lower_white = np.array([0, 0, 200])
    upper_white = np.array([180, 60, 255])

    # 提取颜色掩码
    orange_mask = cv2.inRange(photo, lower_orange, upper_orange)
    white_mask = cv2.inRange(photo, lower_white, upper_white)
    combined_mask = cv2.bitwise_or(orange_mask, white_mask)

    # 形态学操作
    kernel = np.ones((5, 5), np.uint8)
    combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, kernel)
    combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_OPEN, kernel)

    # 查找轮廓
    contours, _ = cv2.findContours(combined_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # 遍历轮廓，找到圆形轮廓（这里简单假设面积最大的轮廓为圆形图标轮廓）
    max_area = 0
    target_contour = None
    min_circularity = 0.7
    for contour in contours:
        # 计算轮廓面积
        area = cv2.contourArea(contour)
        if area < 10000:  # 过滤过小的轮廓（避免噪声）
            continue

        # 计算轮廓周长（第二个参数为True表示闭合轮廓）
        perimeter = cv2.arcLength(contour, True)
        if perimeter == 0:  # 避免除以0
            continue

        # 计算圆形度
        circularity = 4 * math.pi * area / (perimeter ** 2)

        # 筛选：圆形度符合要求，且面积最大的轮廓
        if circularity > min_circularity and area > max_area:
            max_area = area
            target_contour = contour

    if target_contour is None:
        return None

    new_mask = np.zeros_like(combined_mask)
    cv2.drawContours(new_mask, [target_contour], -1, 255, -1)

    r = cv2.bitwise_and(photo, photo, mask=new_mask)
    resultHsv = cv2.cvtColor(r, cv2.COLOR_HSV2BGR)

    x, y, w, h = cv2.boundingRect(target_contour)
    cropped = resultHsv[y:y + h, x:x + w]
    cv2.imwrite(os.path.join(output_dir, name + ".jpg"), cropped)
    return cv2.cvtColor(cropped, cv2.COLOR_BGR2RGB)


def resize_image_if_larger(pli, max_size=840):
    """
    检查PIL图像的分辨率，如果超过max_size×max_size，则等比缩小至最大边为max_size
    参数:
        pil_image: PIL.Image对象，输入的图像
        max_size: 最大尺寸，默认840
    返回:
        PIL.Image对象，处理后的图像
    """
    # 获取原始图像尺寸
    width, height = pli.size

    # 检查是否需要调整大小
    if width > max_size or height > max_size:
        # 计算缩放比例
        scale = max_size / max(width, height)

        # 计算新尺寸（保持整数）
        new_width = int(width * scale)
        new_height = int(height * scale)

        # 等比缩小图像，使用高质量缩放算法
        resized_image = pli.resize((new_width, new_height), Image.Resampling.LANCZOS)
        return resized_image
    else:
        # 如果不需要调整，返回原始图像
        return pli


def img_compare(i1, i2):
    model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
    processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")

    inputs = processor(images=[i1, i2], return_tensors="pt", padding=True)

    # 提取特征
    with torch.no_grad():
        features = model.get_image_features(**inputs)
    # 计算余弦相似度
    similarity = torch.nn.functional.cosine_similarity(features[0], features[1], dim=0)
    return similarity.item()


if __name__ == '__main__':
    for root, dirs, files in os.walk("C:\\Work\\me\\img_compare\\sc"):
        # 遍历当前目录下的所有文件
        for file in files:
            # 构建文件的完整路径
            full_path = os.path.join(root, file)
            # 将路径中的斜杠转换为反斜杠（Windows风格）
            full_path = full_path.replace('/', '\\')
            # 获取文件名（不含扩展名）
            file_name = os.path.splitext(file)[0]
            print(f"开始处理图片：{file_name}")
            try:
                result = extract_icon(image_to_base64(full_path), file_name)

                if result is not None:
                    print(f"{file_name}图标提取成功！")
                    pil_image = Image.fromarray(result)
                    i1 = resize_image_if_larger(pil_image)
                    i2 = Image.open("C:\\Work\\me\\img_compare\\base\\original.png")
                    s = img_compare(i1, i2)
                    print(f"{file_name}余弦相似度：{s:.4f}")  # 越接近1越相似
                else:
                    print(f"{file_name}未能提取图标")
            except Exception as e:
                print(f"发生错误: {str(e)}")
    exit()
