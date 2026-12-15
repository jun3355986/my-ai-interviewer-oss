package com.aiinterviewer.admin.common.security;

import jakarta.annotation.PostConstruct;
import java.nio.charset.StandardCharsets;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class AdminJwtSecretValidator {

    private final String secret;

    public AdminJwtSecretValidator(@Value("${admin.jwt.secret}") String secret) {
        this.secret = secret;
    }

    @PostConstruct
    void validate() {
        if (secret.isBlank() || secret.getBytes(StandardCharsets.UTF_8).length < 32) {
            throw new IllegalStateException("admin.jwt.secret must contain at least 32 bytes");
        }
    }
}
