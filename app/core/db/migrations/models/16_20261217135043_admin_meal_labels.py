from tortoise import BaseDBAsyncClient

# 예전 is_admin 관리자를 ADMIN으로 옮김. is_admin 칸은 배포 중 옛 서버와 되돌리기를 위해 남겨 두고 다음 배포에서 지움 (#484 현지 리뷰)
# SUPER_ADMIN은 배포 뒤 운영 DB에서 지정 (operations.md 2장)
RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS `meal_labels` (
    `id` BIGINT NOT NULL PRIMARY KEY AUTO_INCREMENT,
    `name` VARCHAR(50) NOT NULL,
    `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    `updated_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    `food_id` BIGINT,
    `labeled_by_id` BIGINT,
    `meal_id` BIGINT NOT NULL UNIQUE,
    CONSTRAINT `fk_meal_lab_foods_e3f9977a` FOREIGN KEY (`food_id`) REFERENCES `foods` (`id`) ON DELETE SET NULL,
    CONSTRAINT `fk_meal_lab_users_2dc1be5e` FOREIGN KEY (`labeled_by_id`) REFERENCES `users` (`id`) ON DELETE SET NULL,
    CONSTRAINT `fk_meal_lab_meals_e4b2ddce` FOREIGN KEY (`meal_id`) REFERENCES `meals` (`id`) ON DELETE CASCADE
) CHARACTER SET utf8mb4;
        CREATE TABLE IF NOT EXISTS `food_candidates` (
    `id` BIGINT NOT NULL PRIMARY KEY AUTO_INCREMENT,
    `name` VARCHAR(50) NOT NULL UNIQUE,
    `mfds_code` VARCHAR(100) NOT NULL,
    `serving_size` DECIMAL(10,2) NOT NULL,
    `serving_unit` VARCHAR(2) NOT NULL COMMENT 'G: G\nML: ML',
    `kcal` DECIMAL(10,2),
    `carbs_g` DECIMAL(10,2),
    `sugar_g` DECIMAL(10,2),
    `sodium_mg` DECIMAL(10,2),
    `protein_g` DECIMAL(10,2),
    `fat_g` DECIMAL(10,2),
    `created_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    `updated_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    `updated_by_id` BIGINT,
    CONSTRAINT `fk_food_can_users_bd6cf474` FOREIGN KEY (`updated_by_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
) CHARACTER SET utf8mb4;
        ALTER TABLE `users` ADD `admin_role` VARCHAR(20) COMMENT 'SUPER_ADMIN: SUPER_ADMIN\nADMIN: ADMIN\nVIEWER: VIEWER';
        UPDATE `users` SET `admin_role` = 'ADMIN' WHERE `is_admin` = 1;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `users` DROP COLUMN `admin_role`;
        DROP TABLE IF EXISTS `food_candidates`;
        DROP TABLE IF EXISTS `meal_labels`;"""


MODELS_STATE = (
    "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"
)
