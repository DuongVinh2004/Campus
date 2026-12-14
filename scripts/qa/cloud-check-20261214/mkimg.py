import sys
from PIL import Image, ImageDraw, ImageFont
img = Image.new("RGB", (1000, 260), "white")
d = ImageDraw.Draw(img)
font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 40)
d.text((30, 40), "Thông báo: Sinh viên bị điểm F", fill="black", font=font)
d.text((30, 110), "phải đăng ký học lại học phần đó.", fill="black", font=font)
d.text((30, 180), "Hỏi: học lại thì đóng học phí thế nào?", fill="black", font=font)
img.save(sys.argv[1])
