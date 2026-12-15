package com.aiinterviewer.admin.common.security;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;

class AdminJwtSecretValidatorTest {

    @Test
    void rejectsBlankAndShortSecrets() {
        for (String value : new String[]{" ".repeat(32), "a".repeat(31)}) {
            assertThatThrownBy(new AdminJwtSecretValidator(value)::validate)
                    .isInstanceOf(IllegalStateException.class)
                    .hasMessageContaining("at least 32 bytes");
        }
    }

    @Test
    void acceptsSecretsWithAtLeastThirtyTwoBytes() {
        assertThatCode(new AdminJwtSecretValidator("a".repeat(32))::validate)
                .doesNotThrowAnyException();
    }
}
