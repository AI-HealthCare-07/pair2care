from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS `foods` (
    `id` BIGINT NOT NULL PRIMARY KEY AUTO_INCREMENT,
    `name` VARCHAR(150) NOT NULL,
    `serving_size` DECIMAL(10,2),
    `serving_unit` VARCHAR(2) COMMENT 'G: G\nML: ML',
    `mfds_code` VARCHAR(100) NOT NULL UNIQUE,
    `model_label` VARCHAR(100) NOT NULL UNIQUE,
    `kcal` DECIMAL(10,2),
    `carbs_g` DECIMAL(10,2),
    `sugar_g` DECIMAL(10,2),
    `sodium_mg` DECIMAL(10,2),
    `protein_g` DECIMAL(10,2),
    `fat_g` DECIMAL(10,2),
    `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) CHARACTER SET utf8mb4;
        CREATE TABLE IF NOT EXISTS `meals` (
    `id` BIGINT NOT NULL PRIMARY KEY AUTO_INCREMENT,
    `image_url` VARCHAR(2048) NOT NULL,
    `eaten_at` DATETIME(6) NOT NULL,
    `category` VARCHAR(7) NOT NULL COMMENT 'MEAL: MEAL\nDRINK: DRINK\nDESSERT: DESSERT' DEFAULT 'MEAL',
    `status` VARCHAR(10) NOT NULL COMMENT 'PENDING: PENDING\nPROCESSING: PROCESSING\nCOMPLETED: COMPLETED\nFAILED: FAILED' DEFAULT 'PENDING',
    `retry_count` INT NOT NULL DEFAULT 0,
    `model_version` VARCHAR(50),
    `candidates` JSON,
    `portion` DECIMAL(2,1) NOT NULL DEFAULT 1.0,
    `nutrients` JSON,
    `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    `updated_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    `food_id` BIGINT,
    `user_id` BIGINT NOT NULL,
    CONSTRAINT `fk_meals_foods_6202d9d0` FOREIGN KEY (`food_id`) REFERENCES `foods` (`id`) ON DELETE RESTRICT,
    CONSTRAINT `fk_meals_users_09075b14` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
    KEY `idx_meals_user_id_d675dd` (`user_id`, `eaten_at`)
) CHARACTER SET utf8mb4;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS `meals`;
        DROP TABLE IF EXISTS `foods`;"""


MODELS_STATE = (
    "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"
)
