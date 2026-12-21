import { TrainingPage } from "../../features/training/TrainingPage";
import { TrainingOffice } from "../../features/training/TrainingOffice";

export default function TrainingOfficePage() {
  return (
    <TrainingPage activeNav="training" eyebrow="Phòng Quản lý đào tạo" title="Phòng Đào tạo" feature="training.office"
      description="Kế hoạch năm học, học phần và chương trình, lớp học phần, thời khóa biểu, lịch thi, các đợt đăng ký và công bố.">
      <TrainingOffice />
    </TrainingPage>
  );
}
