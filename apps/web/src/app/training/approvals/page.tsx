import { TrainingPage } from "../../../features/training/TrainingPage";
import { TrainingApprovals } from "../../../features/training/TrainingApprovals";

export default function TrainingApprovalsPage() {
  return (
    <TrainingPage activeNav="trainingApprovals" eyebrow="Ban giám hiệu" title="Phê duyệt kế hoạch" feature="training.office"
      description="Duyệt hoặc trả lại kế hoạch năm học; quyết định học kỳ phụ và lịch học đặc thù.">
      <TrainingApprovals />
    </TrainingPage>
  );
}
