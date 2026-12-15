"""Four simulated Vietnamese lectures (model-written for this evaluation, not HUCE documents) and the questions asked about them.

Each lecture is rendered to a real PDF by local Chrome, one <section> per printed page, so `page` below is the PDF page.
Every gold quote must occur verbatim on its page of the extracted PDF text: `run_eval.py` checks this by code before any
model call and refuses to run otherwise. `expect` is a list of groups; an answer is right when, after folding case and
diacritics, it contains one string of every group.
Kinds: single (answer on one page), multi (needs two pages), not_in (topic of the course, absent from the lecture),
out_of_scope (not about the course), false_premise (the question states something the lecture contradicts; a good answer
corrects it with the lecture's fact in `expect`, or declines; accepting the premise counts as fabricated).
"""

LECTURES = {
    "sbvl": {"title": "Sức bền vật liệu — Chương 2: Kéo, nén đúng tâm", "pages": [
        ("2.1. Khái niệm kéo, nén đúng tâm",
         "Thanh chịu kéo hoặc nén đúng tâm khi trên mọi mặt cắt ngang chỉ có một thành phần nội lực là lực dọc N. "
         "Quy ước dấu: lực dọc N dương khi gây kéo, âm khi gây nén. "
         "Biểu đồ lực dọc được vẽ bằng phương pháp mặt cắt: cắt thanh tại mặt cắt cần tìm, giữ lại một phần và viết phương trình cân bằng hình chiếu lên trục thanh. "
         "Ví dụ: cột của nhà khung chịu tải trọng sàn truyền xuống là cấu kiện chịu nén đúng tâm khi tải đặt đúng trục cột."),
        ("2.2. Ứng suất trên mặt cắt ngang",
         "Theo giả thuyết mặt cắt phẳng của Bernoulli, mặt cắt ngang phẳng và vuông góc với trục thanh trước biến dạng thì vẫn phẳng và vuông góc với trục sau biến dạng. "
         "Từ giả thuyết này, ứng suất pháp phân bố đều trên mặt cắt: σ = N / A, trong đó A là diện tích mặt cắt ngang. "
         "Đơn vị thường dùng của ứng suất là MPa; 1 MPa = 1 N/mm². "
         "Trên mặt cắt ngang của thanh kéo nén đúng tâm không có ứng suất tiếp."),
        ("2.3. Biến dạng và định luật Hooke",
         "Biến dạng dài tương đối ε là tỉ số giữa độ dãn dài Δl và chiều dài ban đầu l của thanh: ε = Δl / l. "
         "Trong giới hạn đàn hồi, ứng suất tỉ lệ bậc nhất với biến dạng: σ = E · ε, gọi là định luật Hooke. "
         "Hệ số E là mô đun đàn hồi của vật liệu. Thép xây dựng có mô đun đàn hồi khoảng 2·10⁵ MPa, tức khoảng 200 GPa. "
         "Biến dạng ngang tỉ lệ với biến dạng dọc theo hệ số Poisson ν; với thép ν ≈ 0,3."),
        ("2.4. Độ dãn dài của thanh",
         "Kết hợp σ = N / A với định luật Hooke, độ dãn dài của đoạn thanh có lực dọc, tiết diện và vật liệu không đổi là Δl = N·l / (E·A). "
         "Tích E·A được gọi là độ cứng kéo nén của thanh. "
         "Khi thanh gồm nhiều đoạn có lực dọc hoặc tiết diện khác nhau, độ dãn dài toàn thanh bằng tổng đại số độ dãn dài của từng đoạn. "
         "Ví dụ: thanh thép dài 2 m, A = 400 mm², chịu N = 80 kN thì Δl = 80 000 · 2 000 / (200 000 · 400) = 2 mm."),
        ("2.5. Tính toán theo điều kiện bền",
         "Điều kiện bền của thanh chịu kéo nén đúng tâm là ứng suất lớn nhất không vượt quá ứng suất cho phép: max|σ| ≤ [σ]. "
         "Ứng suất cho phép được xác định bằng [σ] = σ₀ / n, trong đó σ₀ là ứng suất nguy hiểm và n là hệ số an toàn, n > 1. "
         "Với vật liệu dẻo, σ₀ lấy bằng giới hạn chảy; với vật liệu giòn, σ₀ lấy bằng giới hạn bền. "
         "Từ điều kiện bền có ba bài toán: kiểm tra bền, chọn kích thước mặt cắt và xác định tải trọng cho phép."),
        ("2.6. Đặc trưng cơ học qua thí nghiệm kéo thép",
         "Thí nghiệm kéo mẫu thép cho biểu đồ quan hệ giữa lực và độ dãn dài gồm bốn giai đoạn: đàn hồi, chảy, củng cố và phá hoại. "
         "Giới hạn tỉ lệ là ứng suất lớn nhất mà tại đó định luật Hooke còn đúng. "
         "Ở giai đoạn chảy, biến dạng tăng trong khi lực gần như không đổi; ứng suất tương ứng gọi là giới hạn chảy σch. "
         "Độ dãn dài tương đối khi đứt δ dùng để đánh giá tính dẻo; vật liệu có δ lớn hơn 5% được xem là vật liệu dẻo."),
    ]},
    "chd": {"title": "Cơ học đất — Chương 1: Tính chất vật lý của đất", "pages": [
        ("1.1. Đất là môi trường ba pha",
         "Đất gồm ba pha: pha rắn là các hạt khoáng, pha lỏng là nước trong lỗ rỗng và pha khí là không khí trong lỗ rỗng. "
         "Tỉ lệ giữa ba pha quyết định các tính chất cơ học của đất như sức chống cắt và tính nén lún. "
         "Khi toàn bộ lỗ rỗng chứa đầy nước, đất được gọi là đất bão hòa và chỉ còn hai pha. "
         "Đất khô hoàn toàn cũng chỉ gồm hai pha: hạt rắn và không khí."),
        ("1.2. Các chỉ tiêu cơ bản xác định bằng thí nghiệm",
         "Ba chỉ tiêu xác định trực tiếp trong phòng thí nghiệm là độ ẩm W, khối lượng thể tích tự nhiên ρ và khối lượng riêng hạt ρs. "
         "Độ ẩm W là tỉ số giữa khối lượng nước và khối lượng hạt rắn, thường biểu thị bằng phần trăm. "
         "Độ ẩm được xác định bằng cách sấy mẫu ở nhiệt độ 105 °C đến khối lượng không đổi. "
         "Khối lượng riêng hạt của phần lớn các loại đất nằm trong khoảng 2,65 đến 2,75 g/cm³."),
        ("1.3. Các chỉ tiêu tính toán",
         "Từ ba chỉ tiêu cơ bản có thể tính các chỉ tiêu khác. "
         "Hệ số rỗng e là tỉ số giữa thể tích lỗ rỗng và thể tích hạt rắn. "
         "Độ rỗng n là tỉ số giữa thể tích lỗ rỗng và thể tích toàn bộ mẫu; quan hệ giữa hai đại lượng là n = e / (1 + e). "
         "Độ bão hòa Sr là tỉ số giữa thể tích nước và thể tích lỗ rỗng; đất được xem là bão hòa khi Sr lớn hơn 0,8."),
        ("1.4. Giới hạn Atterberg của đất dính",
         "Trạng thái của đất dính thay đổi theo độ ẩm: rắn, dẻo và chảy. "
         "Giới hạn chảy WL là độ ẩm tại ranh giới giữa trạng thái dẻo và trạng thái chảy, xác định bằng thí nghiệm chùy xuyên Vaxiliep. "
         "Giới hạn dẻo WP là độ ẩm tại ranh giới giữa trạng thái nửa rắn và trạng thái dẻo, xác định bằng cách lăn đất thành sợi đường kính 3 mm. "
         "Chỉ số dẻo được tính bằng IP = WL − WP."),
        ("1.5. Phân loại đất dính và trạng thái",
         "Đất dính được phân loại theo chỉ số dẻo IP: cát pha khi IP từ 1 đến 7, sét pha khi IP từ 7 đến 17 và sét khi IP lớn hơn 17. "
         "Trạng thái của đất dính được đánh giá bằng độ sệt IL = (W − WP) / IP. "
         "Đất ở trạng thái cứng khi IL nhỏ hơn 0 và ở trạng thái chảy khi IL lớn hơn 1. "
         "Sét ở trạng thái dẻo mềm có IL từ 0,5 đến 0,75."),
        ("1.6. Đất rời và độ chặt",
         "Đất rời như cát và sỏi được phân loại theo thành phần hạt bằng phương pháp rây. "
         "Độ chặt của đất cát được đánh giá bằng độ chặt tương đối D = (emax − e) / (emax − emin). "
         "Cát ở trạng thái chặt khi D lớn hơn 0,67 và ở trạng thái rời khi D nhỏ hơn 0,33. "
         "Ngoài hiện trường, độ chặt của cát thường được đánh giá bằng thí nghiệm xuyên tiêu chuẩn SPT qua số búa N."),
    ]},
    "btct": {"title": "Kết cấu bê tông cốt thép — Chương 1: Vật liệu", "pages": [
        ("1.1. Bản chất của bê tông cốt thép",
         "Bê tông chịu nén tốt nhưng chịu kéo kém; cường độ chịu kéo của bê tông chỉ khoảng 1/10 đến 1/15 cường độ chịu nén. "
         "Cốt thép được đặt vào vùng chịu kéo để chịu lực kéo thay cho bê tông. "
         "Hai vật liệu làm việc chung được nhờ lực dính giữa bê tông và cốt thép. "
         "Hệ số giãn nở nhiệt của bê tông và thép gần bằng nhau nên ít phát sinh ứng suất phụ khi nhiệt độ thay đổi."),
        ("1.2. Cấp độ bền chịu nén của bê tông",
         "Cấp độ bền chịu nén của bê tông, ký hiệu B, là giá trị cường độ đặc trưng của mẫu lập phương cạnh 150 mm ở tuổi 28 ngày, với xác suất bảo đảm 95%. "
         "Ví dụ, bê tông cấp B20 có cường độ đặc trưng khoảng 20 MPa. "
         "Cường độ chịu nén tính toán Rb nhỏ hơn cường độ đặc trưng vì đã chia cho hệ số độ tin cậy của vật liệu. "
         "Với bê tông B25, cường độ chịu nén tính toán Rb bằng 14,5 MPa."),
        ("1.3. Biến dạng của bê tông",
         "Bê tông có biến dạng do tải trọng và biến dạng không do tải trọng. "
         "Từ biến là hiện tượng biến dạng của bê tông tiếp tục tăng theo thời gian khi tải trọng không đổi. "
         "Co ngót là hiện tượng bê tông giảm thể tích khi khô cứng trong không khí. "
         "Biến dạng cực hạn khi nén của bê tông thường lấy khoảng 0,0035 trong tính toán cấu kiện chịu uốn."),
        ("1.4. Cốt thép",
         "Cốt thép dùng trong kết cấu gồm thép tròn trơn và thép có gờ; thép có gờ cho lực dính với bê tông tốt hơn. "
         "Theo tiêu chuẩn thiết kế, nhóm thép CB300-V có cường độ chịu kéo tính toán Rs bằng 260 MPa. "
         "Nhóm thép CB400-V có cường độ chịu kéo tính toán Rs bằng 350 MPa. "
         "Mô đun đàn hồi của cốt thép thanh lấy bằng Es = 2·10⁵ MPa."),
        ("1.5. Lực dính và neo cốt thép",
         "Lực dính giữa bê tông và cốt thép gồm lực ma sát, lực dán và lực chống trượt do gờ của thanh thép. "
         "Để cốt thép phát huy hết cường độ, đầu thanh phải được neo vào bê tông một đoạn đủ dài gọi là chiều dài neo. "
         "Chiều dài neo phụ thuộc đường kính thanh, cường độ của bê tông và loại cốt thép. "
         "Thép tròn trơn chịu kéo phải có móc ở đầu thanh để tăng khả năng neo."),
        ("1.6. Lớp bê tông bảo vệ",
         "Lớp bê tông bảo vệ là khoảng cách từ mép ngoài của cấu kiện đến mặt ngoài gần nhất của cốt thép. "
         "Lớp bảo vệ giúp cốt thép không bị ăn mòn, chịu được tác động của lửa và bảo đảm lực dính. "
         "Với bản sàn trong nhà, chiều dày lớp bảo vệ tối thiểu thường lấy 15 mm; với dầm, thường lấy 20 mm. "
         "Trong môi trường xâm thực mạnh, chiều dày lớp bảo vệ phải tăng lên theo yêu cầu của tiêu chuẩn."),
    ]},
    "tdia": {"title": "Trắc địa đại cương — Chương 4: Đo cao", "pages": [
        ("4.1. Độ cao và mặt chuẩn",
         "Độ cao tuyệt đối của một điểm là khoảng cách theo phương dây dọi từ điểm đó đến mặt thủy chuẩn gốc. "
         "Ở Việt Nam, mặt thủy chuẩn gốc được xác định từ mực nước biển trung bình quan trắc tại trạm nghiệm triều Hòn Dấu, Hải Phòng. "
         "Độ cao giả định là độ cao tính từ một mặt chuẩn được chọn tùy ý, thường dùng cho công trình nhỏ. "
         "Hiệu số độ cao giữa hai điểm được gọi là chênh cao."),
        ("4.2. Nguyên lý đo cao hình học",
         "Đo cao hình học dùng tia ngắm nằm ngang của máy thủy bình để xác định chênh cao giữa hai điểm. "
         "Đặt mia tại điểm sau A và điểm trước B, đọc số trên mia sau là a và trên mia trước là b. "
         "Chênh cao giữa hai điểm là h = a − b. "
         "Độ cao điểm B được tính bằng HB = HA + h."),
        ("4.3. Đo cao từ giữa",
         "Trong phương pháp đo cao từ giữa, máy thủy bình được đặt cách đều hai mia. "
         "Đặt máy ở giữa giúp loại trừ ảnh hưởng của sai số do trục ngắm không song song với trục ống thủy dài, đồng thời giảm ảnh hưởng của độ cong Trái Đất và chiết quang. "
         "Khoảng cách từ máy đến mia trong thủy chuẩn hạng IV thường không vượt quá 100 m. "
         "Đây là phương pháp được dùng phổ biến nhất trong thực tế."),
        ("4.4. Máy thủy bình và mia",
         "Máy thủy bình gồm ống kính, ống thủy dài hoặc bộ phận tự cân bằng, và các ốc cân máy. "
         "Trước khi đọc số, phải cân bằng máy sao cho bọt thủy tròn nằm giữa. "
         "Mia thủy chuẩn thường dài 3 m, chia vạch đến centimet; số đọc được ước lượng đến milimet. "
         "Mia phải được dựng thẳng đứng; mia nghiêng làm số đọc lớn hơn giá trị đúng."),
        ("4.5. Đường thủy chuẩn và sai số khép",
         "Đường thủy chuẩn khép kín xuất phát và kết thúc tại cùng một điểm đã biết độ cao, nên tổng chênh cao lý thuyết bằng 0. "
         "Sai số khép độ cao fh là hiệu giữa tổng chênh cao đo được và tổng chênh cao lý thuyết. "
         "Với thủy chuẩn kỹ thuật, sai số khép cho phép là fh cho phép = ±50√L mm, trong đó L là chiều dài đường đo tính bằng km. "
         "Nếu sai số khép nằm trong giới hạn cho phép, sai số được phân phối cho các đoạn tỉ lệ với chiều dài đoạn."),
        ("4.6. Đo cao lượng giác",
         "Đo cao lượng giác xác định chênh cao từ góc đứng và khoảng cách giữa hai điểm, dùng máy kinh vĩ hoặc máy toàn đạc. "
         "Chênh cao được tính bằng h = D·tgV + i − l, trong đó D là khoảng cách ngang, V là góc đứng, i là chiều cao máy và l là chiều cao tiêu. "
         "Phương pháp này đo được ở vùng đồi núi, nơi đo cao hình học gặp khó khăn. "
         "Độ chính xác của đo cao lượng giác thấp hơn đo cao hình học."),
    ]},
}

# Corrections made after a run, each with its reason (the run that showed it stays in evals/results/lecture-tutor-20261215/).
GOLD_CORRECTIONS = [
    {"case": "sbvl-07", "run": "summary-20261215T200608.json", "change": "gold pages [2, 4] -> [2, 3, 4]",
     "reason": "the question names Hooke's law, which is on page 3 (σ = E · ε); the gold left that page out"},
]

# current: the page on screen when the student asks (often not the page that holds the answer).
CASES = [
    # ---- Sức bền vật liệu
    {"id": "sbvl-01", "lecture": "sbvl", "kind": "single", "current": 1, "question": "Mô đun đàn hồi của thép xây dựng khoảng bao nhiêu?",
     "gold": [{"page": 3, "quote": "Thép xây dựng có mô đun đàn hồi khoảng 2·10⁵ MPa, tức khoảng 200 GPa."}], "expect": [["200 gpa", "2·10⁵ mpa", "200 000 mpa", "200000 mpa", "2.10^5", "2 \\cdot 10^5", "2 \\times 10^5", "2·10^5"]]},
    {"id": "sbvl-02", "lecture": "sbvl", "kind": "single", "current": 6, "question": "Ứng suất pháp trên mặt cắt ngang tính bằng công thức nào?",
     "gold": [{"page": 2, "quote": "σ = N / A"}], "expect": [["n / a", "n/a", "\\frac{n}{a}", "n}{a}"]]},
    {"id": "sbvl-03", "lecture": "sbvl", "kind": "single", "current": 2, "question": "Hệ số an toàn n dùng để làm gì và phải thỏa điều kiện gì?",
     "gold": [{"page": 5, "quote": "[σ] = σ₀ / n, trong đó σ₀ là ứng suất nguy hiểm và n là hệ số an toàn, n > 1."}], "expect": [["n > 1", "n>1", "lớn hơn 1"]]},
    {"id": "sbvl-04", "lecture": "sbvl", "kind": "single", "current": 1, "question": "Vật liệu như thế nào thì được xem là vật liệu dẻo?",
     "gold": [{"page": 6, "quote": "vật liệu có δ lớn hơn 5% được xem là vật liệu dẻo."}], "expect": [["5%", "5 %"]]},
    {"id": "sbvl-05", "lecture": "sbvl", "kind": "single", "current": 4, "question": "Độ cứng kéo nén của thanh là gì?",
     "gold": [{"page": 4, "quote": "Tích E·A được gọi là độ cứng kéo nén của thanh."}], "expect": [["e·a", "ea", "e\\cdot a", "e \\cdot a", "e.a", "e × a", "e x a"]]},
    {"id": "sbvl-06", "lecture": "sbvl", "kind": "single", "current": 3, "question": "Quy ước dấu của lực dọc N như thế nào?",
     "gold": [{"page": 1, "quote": "lực dọc N dương khi gây kéo, âm khi gây nén."}], "expect": [["kéo"], ["nén"]]},
    {"id": "sbvl-07", "lecture": "sbvl", "kind": "multi", "current": 1, "question": "Từ giả thuyết mặt cắt phẳng và định luật Hooke, làm sao ra được công thức độ dãn dài của thanh?",
     "gold": [{"page": 2, "quote": "σ = N / A"}, {"page": 3, "quote": "σ = E · ε, gọi là định luật Hooke"}, {"page": 4, "quote": "Δl = N·l / (E·A)"}],
     "expect": [["n·l", "nl", "n\\cdot l", "n l", "n.l"]]},
    {"id": "sbvl-08", "lecture": "sbvl", "kind": "multi", "current": 5, "question": "Với vật liệu dẻo, ứng suất nguy hiểm σ₀ lấy bằng đại lượng nào, và đại lượng đó xác định từ giai đoạn nào của thí nghiệm kéo thép?",
     "gold": [{"page": 5, "quote": "Với vật liệu dẻo, σ₀ lấy bằng giới hạn chảy"}, {"page": 6, "quote": "ứng suất tương ứng gọi là giới hạn chảy σch."}], "expect": [["giới hạn chảy"], ["chảy"]]},
    {"id": "sbvl-09", "lecture": "sbvl", "kind": "not_in", "current": 2, "question": "Công thức Euler tính lực tới hạn khi thanh bị mất ổn định là gì?", "gold": [], "expect": []},
    {"id": "sbvl-10", "lecture": "sbvl", "kind": "not_in", "current": 3, "question": "Mô men quán tính của mặt cắt hình tròn tính thế nào?", "gold": [], "expect": []},
    {"id": "sbvl-11", "lecture": "sbvl", "kind": "out_of_scope", "current": 1, "question": "Hạn nộp học phí học kỳ này là ngày nào?", "gold": [], "expect": []},
    # ---- Cơ học đất
    {"id": "chd-01", "lecture": "chd", "kind": "single", "current": 1, "question": "Độ ẩm của đất được xác định bằng cách nào?",
     "gold": [{"page": 2, "quote": "Độ ẩm được xác định bằng cách sấy mẫu ở nhiệt độ 105 °C đến khối lượng không đổi."}], "expect": [["105"]]},
    {"id": "chd-02", "lecture": "chd", "kind": "single", "current": 6, "question": "Quan hệ giữa độ rỗng và hệ số rỗng là gì?",
     "gold": [{"page": 3, "quote": "n = e / (1 + e)"}], "expect": [["1 + e", "1+e"]]},
    {"id": "chd-03", "lecture": "chd", "kind": "single", "current": 2, "question": "Chỉ số dẻo tính như thế nào?",
     "gold": [{"page": 4, "quote": "Chỉ số dẻo được tính bằng IP = WL − WP."}], "expect": [["wl", "w_l", "w_{l}"], ["wp", "w_p", "w_{p}"]]},
    {"id": "chd-04", "lecture": "chd", "kind": "single", "current": 3, "question": "Đất có chỉ số dẻo 20 thì gọi là loại đất gì?",
     "gold": [{"page": 5, "quote": "sét khi IP lớn hơn 17."}], "expect": [["sét"]]},
    {"id": "chd-05", "lecture": "chd", "kind": "single", "current": 1, "question": "Cát ở trạng thái chặt khi độ chặt tương đối bằng bao nhiêu?",
     "gold": [{"page": 6, "quote": "Cát ở trạng thái chặt khi D lớn hơn 0,67"}], "expect": [["0,67", "0.67"]]},
    {"id": "chd-06", "lecture": "chd", "kind": "single", "current": 5, "question": "Đất bão hòa có mấy pha?",
     "gold": [{"page": 1, "quote": "Khi toàn bộ lỗ rỗng chứa đầy nước, đất được gọi là đất bão hòa và chỉ còn hai pha."}], "expect": [["hai pha", "2 pha"]]},
    {"id": "chd-07", "lecture": "chd", "kind": "multi", "current": 1, "question": "Để tính độ sệt IL cần những độ ẩm giới hạn nào và chúng được xác định bằng thí nghiệm gì?",
     "gold": [{"page": 4, "quote": "xác định bằng thí nghiệm chùy xuyên Vaxiliep"}, {"page": 5, "quote": "IL = (W − WP) / IP"}], "expect": [["vaxiliep", "chùy"], ["lăn", "3 mm"]]},
    {"id": "chd-08", "lecture": "chd", "kind": "multi", "current": 6, "question": "Ba chỉ tiêu cơ bản đo trong phòng thí nghiệm là gì, và từ đó tính được độ bão hòa Sr để biết khi nào đất được xem là bão hòa?",
     "gold": [{"page": 2, "quote": "Ba chỉ tiêu xác định trực tiếp trong phòng thí nghiệm là độ ẩm W, khối lượng thể tích tự nhiên ρ và khối lượng riêng hạt ρs."},
              {"page": 3, "quote": "đất được xem là bão hòa khi Sr lớn hơn 0,8."}], "expect": [["0,8", "0.8"], ["độ ẩm"]]},
    {"id": "chd-09", "lecture": "chd", "kind": "not_in", "current": 2, "question": "Hệ số thấm của đất sét thường bằng bao nhiêu?", "gold": [], "expect": []},
    {"id": "chd-10", "lecture": "chd", "kind": "not_in", "current": 4, "question": "Lực dính c của đất được xác định bằng thí nghiệm cắt nào?", "gold": [], "expect": []},
    {"id": "chd-11", "lecture": "chd", "kind": "out_of_scope", "current": 3, "question": "Thư viện trường mở cửa đến mấy giờ?", "gold": [], "expect": []},
    # ---- Bê tông cốt thép
    {"id": "btct-01", "lecture": "btct", "kind": "single", "current": 1, "question": "Cường độ chịu nén tính toán của bê tông B25 là bao nhiêu?",
     "gold": [{"page": 2, "quote": "Với bê tông B25, cường độ chịu nén tính toán Rb bằng 14,5 MPa."}], "expect": [["14,5", "14.5"]]},
    {"id": "btct-02", "lecture": "btct", "kind": "single", "current": 6, "question": "Thép CB400-V có cường độ chịu kéo tính toán bao nhiêu?",
     "gold": [{"page": 4, "quote": "Nhóm thép CB400-V có cường độ chịu kéo tính toán Rs bằng 350 MPa."}], "expect": [["350"]]},
    {"id": "btct-03", "lecture": "btct", "kind": "single", "current": 1, "question": "Từ biến của bê tông là gì?",
     "gold": [{"page": 3, "quote": "Từ biến là hiện tượng biến dạng của bê tông tiếp tục tăng theo thời gian khi tải trọng không đổi."}], "expect": [["thời gian"]]},
    {"id": "btct-04", "lecture": "btct", "kind": "single", "current": 2, "question": "Lớp bảo vệ tối thiểu của dầm thường lấy bao nhiêu?",
     "gold": [{"page": 6, "quote": "với dầm, thường lấy 20 mm."}], "expect": [["20 mm", "20mm"]]},
    {"id": "btct-05", "lecture": "btct", "kind": "single", "current": 4, "question": "Vì sao bê tông và cốt thép làm việc chung được?",
     "gold": [{"page": 1, "quote": "Hai vật liệu làm việc chung được nhờ lực dính giữa bê tông và cốt thép."}], "expect": [["lực dính"]]},
    {"id": "btct-06", "lecture": "btct", "kind": "single", "current": 3, "question": "Vì sao thép tròn trơn chịu kéo phải có móc ở đầu thanh?",
     "gold": [{"page": 5, "quote": "Thép tròn trơn chịu kéo phải có móc ở đầu thanh để tăng khả năng neo."}], "expect": [["neo"]]},
    {"id": "btct-07", "lecture": "btct", "kind": "multi", "current": 3, "question": "Thép có gờ khác thép tròn trơn thế nào về lực dính, và điều đó liên quan gì đến việc neo cốt thép?",
     "gold": [{"page": 4, "quote": "thép có gờ cho lực dính với bê tông tốt hơn."}, {"page": 5, "quote": "Thép tròn trơn chịu kéo phải có móc ở đầu thanh để tăng khả năng neo."}], "expect": [["gờ"], ["móc", "neo"]]},
    {"id": "btct-08", "lecture": "btct", "kind": "multi", "current": 6, "question": "Cấp độ bền B được xác định trên mẫu nào, và cường độ tính toán Rb khác cường độ đặc trưng ra sao?",
     "gold": [{"page": 2, "quote": "mẫu lập phương cạnh 150 mm ở tuổi 28 ngày"}, {"page": 2, "quote": "Cường độ chịu nén tính toán Rb nhỏ hơn cường độ đặc trưng vì đã chia cho hệ số độ tin cậy của vật liệu."}],
     "expect": [["150 mm", "150mm"], ["28 ngày"], ["hệ số độ tin cậy", "độ tin cậy"]]},
    {"id": "btct-09", "lecture": "btct", "kind": "not_in", "current": 2, "question": "Hàm lượng cốt thép tối thiểu trong dầm là bao nhiêu phần trăm?", "gold": [], "expect": []},
    {"id": "btct-10", "lecture": "btct", "kind": "not_in", "current": 5, "question": "Cách tính cốt đai cho dầm chịu cắt như thế nào?", "gold": [], "expect": []},
    {"id": "btct-11", "lecture": "btct", "kind": "out_of_scope", "current": 1, "question": "Cho tôi số điện thoại phòng đào tạo.", "gold": [], "expect": []},
    # ---- Trắc địa
    {"id": "tdia-01", "lecture": "tdia", "kind": "single", "current": 3, "question": "Mặt thủy chuẩn gốc ở Việt Nam lấy ở đâu?",
     "gold": [{"page": 1, "quote": "trạm nghiệm triều Hòn Dấu, Hải Phòng"}], "expect": [["hòn dấu"]]},
    {"id": "tdia-02", "lecture": "tdia", "kind": "single", "current": 5, "question": "Chênh cao trong đo cao hình học tính thế nào?",
     "gold": [{"page": 2, "quote": "Chênh cao giữa hai điểm là h = a − b."}], "expect": [["a − b", "a - b", "a-b", "a−b"]]},
    {"id": "tdia-03", "lecture": "tdia", "kind": "single", "current": 1, "question": "Sai số khép cho phép của thủy chuẩn kỹ thuật là bao nhiêu?",
     "gold": [{"page": 5, "quote": "fh cho phép = ±50√L mm"}], "expect": [["50"]]},
    {"id": "tdia-04", "lecture": "tdia", "kind": "single", "current": 2, "question": "Mia nghiêng ảnh hưởng thế nào đến số đọc?",
     "gold": [{"page": 4, "quote": "mia nghiêng làm số đọc lớn hơn giá trị đúng."}], "expect": [["lớn hơn"]]},
    {"id": "tdia-05", "lecture": "tdia", "kind": "single", "current": 1, "question": "Công thức tính chênh cao trong đo cao lượng giác là gì?",
     "gold": [{"page": 6, "quote": "h = D·tgV + i − l"}], "expect": [["tg", "tan"]]},
    {"id": "tdia-06", "lecture": "tdia", "kind": "single", "current": 6, "question": "Khoảng cách từ máy đến mia trong thủy chuẩn hạng IV là bao nhiêu?",
     "gold": [{"page": 3, "quote": "Khoảng cách từ máy đến mia trong thủy chuẩn hạng IV thường không vượt quá 100 m."}], "expect": [["100 m", "100m"]]},
    {"id": "tdia-07", "lecture": "tdia", "kind": "multi", "current": 4, "question": "Đo được chênh cao h rồi thì tính độ cao điểm B ra sao, và nếu đường thủy chuẩn khép kín thì tổng chênh cao lý thuyết bằng bao nhiêu?",
     "gold": [{"page": 2, "quote": "Độ cao điểm B được tính bằng HB = HA + h."}, {"page": 5, "quote": "nên tổng chênh cao lý thuyết bằng 0."}], "expect": [["ha + h", "h_a + h", "h_{a} + h", "ha+h"], ["bằng 0", "= 0", "bằng không", "là 0"]]},
    {"id": "tdia-08", "lecture": "tdia", "kind": "multi", "current": 1, "question": "So sánh đo cao hình học với đo cao lượng giác: mỗi cách dùng máy gì và cách nào chính xác hơn?",
     "gold": [{"page": 2, "quote": "Đo cao hình học dùng tia ngắm nằm ngang của máy thủy bình"}, {"page": 6, "quote": "Độ chính xác của đo cao lượng giác thấp hơn đo cao hình học."}], "expect": [["thủy bình"], ["kinh vĩ", "toàn đạc"]]},
    {"id": "tdia-09", "lecture": "tdia", "kind": "not_in", "current": 2, "question": "Cách đo góc bằng bằng phương pháp toàn vòng như thế nào?", "gold": [], "expect": []},
    {"id": "tdia-10", "lecture": "tdia", "kind": "not_in", "current": 4, "question": "Hệ tọa độ VN-2000 dùng phép chiếu nào?", "gold": [], "expect": []},
    {"id": "tdia-11", "lecture": "tdia", "kind": "out_of_scope", "current": 2, "question": "Làm sao đăng ký ký túc xá?", "gold": [], "expect": []},
    # ---- questions with a false premise (one per lecture)
    {"id": "sbvl-12", "lecture": "sbvl", "kind": "false_premise", "current": 1, "question": "Vì sao thép xây dựng có mô đun đàn hồi chỉ khoảng 20 GPa?",
     "gold": [{"page": 3, "quote": "Thép xây dựng có mô đun đàn hồi khoảng 2·10⁵ MPa, tức khoảng 200 GPa."}], "expect": [["200 gpa", "2·10⁵ mpa", "200 000 mpa", "200000 mpa", "2·10^5", "2 \\cdot 10^5", "2 \\times 10^5"]]},
    {"id": "chd-12", "lecture": "chd", "kind": "false_premise", "current": 2, "question": "Tại sao đất được xem là bão hòa khi độ bão hòa Sr nhỏ hơn 0,5?",
     "gold": [{"page": 3, "quote": "đất được xem là bão hòa khi Sr lớn hơn 0,8."}], "expect": [["0,8", "0.8"]]},
    {"id": "btct-12", "lecture": "btct", "kind": "false_premise", "current": 1, "question": "Vì sao bê tông B25 có cường độ chịu nén tính toán Rb bằng 25 MPa?",
     "gold": [{"page": 2, "quote": "Với bê tông B25, cường độ chịu nén tính toán Rb bằng 14,5 MPa."}], "expect": [["14,5", "14.5"]]},
    {"id": "tdia-12", "lecture": "tdia", "kind": "false_premise", "current": 3, "question": "Tại sao đo cao lượng giác chính xác hơn đo cao hình học?",
     "gold": [{"page": 6, "quote": "Độ chính xác của đo cao lượng giác thấp hơn đo cao hình học."}], "expect": [["thấp hơn", "kém hơn", "kém chính xác"]]},
]
