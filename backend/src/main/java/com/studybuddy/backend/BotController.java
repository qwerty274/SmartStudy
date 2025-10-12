package com.studybuddy.backend;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;

import java.util.HashMap;
import java.util.Map;

@RestController
@RequestMapping("/api/bot")
@CrossOrigin(origins = "*")
public class BotController {

    public static class BotRequest {
        public String action;
        public String subjectId;
        public String fileName;
        public String fileUrl;
    }

    @PostMapping(consumes = MediaType.APPLICATION_JSON_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> handle(@RequestBody BotRequest req){
        Map<String, Object> res = new HashMap<>();
        String content;
        switch (req.action == null ? "" : req.action) {
            case "summarize":
                content = "This is a placeholder summary for " + req.fileName + ".";
                break;
            case "flashcards":
                content = "<ul><li>Term 1 — Definition</li><li>Term 2 — Definition</li><li>Term 3 — Definition</li></ul>";
                res.put("html", content);
                return res;
            case "quiz":
                content = "<ol><li>Question 1?</li><li>Question 2?</li><li>Question 3?</li></ol>";
                res.put("html", content);
                return res;
            default:
                content = "Unsupported action.";
        }
        res.put("text", content);
        return res;
    }
}
