from flask import Flask, request, jsonify
import base64
import math
import os
from io import BytesIO
import logging
import cv2
import numpy as np
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor
from flask_cors import CORS


app = Flask(__name__)
CORS(app)
# 当前 http_img_compare_clip.py 文件的绝对路径
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 相对路径：参考图片路径
REFERENCE_IMAGE_PATH = os.path.join(BASE_DIR, "original.png")
# 相对路径：图标提取结果输出路径
OUTPUT_DIR = os.path.join(BASE_DIR, "../..", "tasResult")


logging.basicConfig(
    level=logging.INFO,  # 最低日志级别
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),               # 输出到控制台
        logging.FileHandler("run.log", "a", encoding="utf-8")  # 追加写到文件
    ]
)


# 图片转换为Base64字符串
def image_to_base64(image_path, add_prefix=True):
    try:
        with Image.open(image_path) as iii:
            buffered = BytesIO()
            img_format = iii.format.lower()
            iii.save(buffered, format=img_format)
            img_bytes = buffered.getvalue()
            base64_str = base64.b64encode(img_bytes).decode('utf-8')
            if add_prefix:
                base64_str = f"data:image/{img_format};base64,{base64_str}"
            return base64_str
    except Exception as e:
        logging.info(f"转换图片时出错: {e}")
        return None


# Base64 转图片
def base64_to_image(base64_str):
    if ',' in base64_str:
        base64_str = base64_str.split(',')[1]
    image_bytes = base64.b64decode(base64_str)
    image_stream = BytesIO(image_bytes)
    image = Image.open(image_stream)
    if image.mode in ('RGBA', 'P'):
        image = image.convert('RGB')
    return image


def extract_icon(base64_str, name, output_dir=OUTPUT_DIR):
    logging.info("=== 提取图标开始 ===")
    os.makedirs(output_dir, exist_ok=True)

    # 去掉 Base64 前缀
    if base64_str.startswith('data:image'):
        base64_str = base64_str.split(',')[1]

    # Base64 → 图片（HSV）
    img_bytes = base64.b64decode(base64_str)
    _pi = Image.open(BytesIO(img_bytes))
    photo = cv2.cvtColor(np.array(_pi), cv2.COLOR_RGB2HSV)

    # 只保留橙色范围
    lower_orange = np.array([10, 100, 100])
    upper_orange = np.array([25, 255, 255])
    orange_mask = cv2.inRange(photo, lower_orange, upper_orange)

    # 去噪
    kernel = np.ones((5, 5), np.uint8)
    orange_mask = cv2.morphologyEx(orange_mask, cv2.MORPH_CLOSE, kernel)
    orange_mask = cv2.morphologyEx(orange_mask, cv2.MORPH_OPEN, kernel)

    # 查找轮廓
    contours, _ = cv2.findContours(orange_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    max_area = 0
    target_contour = None
    min_circularity = 0.5

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 10000:
            continue
        perimeter = cv2.arcLength(contour, True)
        if perimeter == 0:
            continue
        circularity = 4 * math.pi * area / (perimeter ** 2)
        if circularity > min_circularity and area > max_area:
            max_area = area
            target_contour = contour

    if target_contour is None:
        return None

    # 只保留目标轮廓
    new_mask = np.zeros_like(orange_mask)
    cv2.drawContours(new_mask, [target_contour], -1, 255, -1)
    r = cv2.bitwise_and(photo, photo, mask=new_mask)
    resultBgr = cv2.cvtColor(r, cv2.COLOR_HSV2BGR)

    # 裁剪
    x, y, w, h = cv2.boundingRect(target_contour)
    cropped = resultBgr[y:y + h, x:x + w]

    # 保存
    cv2.imwrite(os.path.join(output_dir, name + ".jpg"), cropped)
    logging.info("=== 提取图标结束 ===")
    return cv2.cvtColor(cropped, cv2.COLOR_BGR2RGB)


# 检查图像大小并缩放
def resize_image_if_larger(pli, max_size=840):
    width, height = pli.size
    if width > max_size or height > max_size:
        scale = max_size / max(width, height)
        new_width = int(width * scale)
        new_height = int(height * scale)
        resized_image = pli.resize((new_width, new_height), Image.Resampling.LANCZOS)
        return resized_image
    else:
        return pli


# 计算余弦相似度
def img_compare(i1, i2):
    model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
    processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
    inputs = processor(images=[i1, i2], return_tensors="pt", padding=True)
    with torch.no_grad():
        features = model.get_image_features(**inputs)
    similarity = torch.nn.functional.cosine_similarity(features[0], features[1], dim=0)
    return similarity.item()


# API接口
@app.route('/compare', methods=['POST'])
def compare_images():
    data = request.get_json()

    if not data or 'image_base64' not in data:
        return jsonify({"similarity_score": 0}), 200

    base64_str = data['image_base64']
    try:
        result = extract_icon(base64_str, "extracted_icon", output_dir=OUTPUT_DIR)
        if result is None:
            logging.info("提取图标失败")
            return jsonify({"similarity_score": 0}), 200

        pil_image = Image.fromarray(result)
        i1 = resize_image_if_larger(pil_image)
        i2 = Image.open(REFERENCE_IMAGE_PATH)

        similarity_score = img_compare(i1, i2)
        # 打印相似度
        logging.info("相似度: %s", similarity_score)
        return jsonify({"similarity_score": round(similarity_score, 4)})
    except Exception as e:
        logging.info("对比异常", e)
        return jsonify({"similarity_score": 0}), 200


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
