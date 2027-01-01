import { TrainingPage } from "../../features/training/TrainingPage";
import { TrainingOffice } from "../../features/training/TrainingOffice";

export default function TrainingOfficePage() {
  return (
    <TrainingPage activeNav="training" title="Phòng Đào tạo" feature="training.office"
      description="Năm học, lớp, lịch và công bố từng học kỳ.">
      <TrainingOffice />
    </TrainingPage>
  );
}
