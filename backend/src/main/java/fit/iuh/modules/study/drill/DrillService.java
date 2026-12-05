package fit.iuh.modules.study.drill;

import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;
import java.util.stream.Collectors;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@Service @RequiredArgsConstructor
class DrillService {
    private final DrillCatalog catalog;
    private final DrillHistory history;
    private final DrillGenerator generator;

    Workspace workspace(Task task) {
        var templates = task.skill() == null || task.criterion() != null ? List.<Template>of() : catalog.available(task.skill());
        var current = history.open(task).map(entry -> entry.view(false)).orElse(null);
        return new Workspace(templates, history.recent(task.id()).stream().map(entry -> entry.view(false)).toList(),
                current, task.criterion() == null ? null : task.criterion().description());
    }
    Attempt start(Task task, Start request) {
        if(task.skill()==null) throw conflict("Hãy chọn một kỹ năng của JD trong đầu việc.");
        var existing=history.find(task.id(),request.requestId()).or(()->history.open(task));
        if(existing.isPresent()) return existing.get().view(false);
        var template=resolve(task,request.templateId());
        var target = template == null ? task
                : new Task(task.id(), task.profileId(), task.skill(), template.objective(), task.source(), null);
        Exercise exercise;
        if (template != null && template.kind() == Kind.QUIZ) {
            if (template.choices() == null || template.choices().size() < 2 || template.correctIndex() == null) {
                throw conflict("Câu hỏi trong ngân hàng chưa đầy đủ đáp án.");
            }
            exercise = new Exercise(
                Kind.QUIZ,
                "question-bank",
                template.objective(),
                List.of(new Question(template.objective(), template.choices(), template.correctIndex(),
                    Objects.requireNonNullElse(template.explanation(), ""))),
                List.of()
            );
        } else {
            if(task.source()==null && task.criterion()==null) throw conflict("Chưa có trích dẫn JD cho mục tiêu này để tạo bài luyện.");
            exercise=generate(target,template);
        }
        history.store(target,request.requestId(),template,exercise);
        return history.find(task.id(),request.requestId()).or(()->history.open(task))
            .orElseThrow(()->conflict("Đầu việc hoặc cấu hình đã thay đổi. Hãy tải lại.")).view(false);
    }
    private Template resolve(Task task, Long id) {
        if(id==null) return null;
        if(task.criterion()!=null) throw conflict("Hãy tạo bài luyện theo tiêu chí của đầu việc.");
        return catalog.findPublished(task.skill(), id)
            .orElseThrow(()->conflict("Câu hỏi đã thay đổi hoặc không áp dụng cho kỹ năng này."));
    }
    private Exercise generate(Task task,Template template) {
        try {
            return generator.generate(task,template==null?Kind.GUIDED:template.kind(),focus(task));
        } catch(ResponseStatusException ex) {
            if(ex.getStatusCode().value()==422 && template!=null) catalog.countRejected(template.id());
            throw ex;
        }
    }
    private String focus(Task task) {
        if (task.criterion() != null) return "";
        return history.recent(task.id()).stream().filter(e->e.answer()!=null && !"REJECTED".equals(e.review())
            && e.skill().equals(task.skill()) && e.objective().equals(task.objective())).findFirst()
            .map(e->e.view(false).questions().stream().filter(q->!Objects.equals(q.correct(),q.selected()))
                .map(PublicQuestion::prompt).collect(Collectors.joining(" "))).orElse("");
    }
    Attempt submit(Task task,UUID id,Answer answer) {
        var entry=history.find(task.id(),id).orElseThrow(DrillCatalog::missing);
        if("REJECTED".equals(entry.review())) throw conflict("Bài đã được thu hồi sau đánh giá chất lượng.");
        if(entry.answer()==null) history.submit(entry,answer,score(entry.exercise(),answer));
        var saved=history.find(task.id(),id).orElseThrow(DrillCatalog::missing);
        if(!answer.equals(saved.answer()) || "REJECTED".equals(saved.review())) throw conflict("Bài đã thay đổi. Hãy tải lại kết quả.");
        return saved.view(false);
    }
    static Integer score(Exercise exercise,Answer answer) {
        var qs=exercise.questions();
        if(qs.size()!=answer.choices().size()) throw invalidAnswer();
        if(exercise.kind()==Kind.GUIDED) {
            if(answer.reflection()==null || answer.reflection().isBlank()) throw invalidAnswer();
            return null;
        }
        int points=0;
        for(int i=0;i<qs.size();i++) {
            int choice=answer.choices().get(i);
            if(choice<0 || choice>=qs.get(i).choices().size()) throw invalidAnswer();
            if(choice==qs.get(i).correct()) points++;
        }
        return points;
    }
    private static ResponseStatusException invalidAnswer() {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST,"Hãy hoàn thành tất cả các mục trước khi nộp.");
    }
    private static ResponseStatusException conflict(String message) { return new ResponseStatusException(HttpStatus.CONFLICT,message); }
}
