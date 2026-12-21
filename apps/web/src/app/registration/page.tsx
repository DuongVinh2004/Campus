import { TrainingPage } from "../../features/training/TrainingPage";
import { Registration } from "../../features/training/Registration";

export default function RegistrationPage() {
  return (
    <TrainingPage activeNav="registration" eyebrow="Sinh viên" title="Đăng ký học phần" feature="training.registration"
      description="Chọn lớp học phần trong đợt đăng ký, xin rút bớt học phần, gửi nguyện vọng mở lớp.">
      <Registration />
    </TrainingPage>
  );
}
