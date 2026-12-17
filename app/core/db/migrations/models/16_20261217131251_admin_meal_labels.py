from tortoise import BaseDBAsyncClient

# 기존 is_admin 관리자는 ADMIN으로 옮긴 뒤 칸을 지움 (12/17 권한 개편, SUPER_ADMIN은 배포 뒤 운영 DB에서 지정)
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
        UPDATE `users` SET `admin_role` = 'ADMIN' WHERE `is_admin` = 1;
        ALTER TABLE `users` DROP COLUMN `is_admin`;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE `users` ADD `is_admin` BOOL NOT NULL DEFAULT 0;
        UPDATE `users` SET `is_admin` = 1 WHERE `admin_role` IS NOT NULL;
        ALTER TABLE `users` DROP COLUMN `admin_role`;
        DROP TABLE IF EXISTS `meal_labels`;
        DROP TABLE IF EXISTS `food_candidates`;"""


MODELS_STATE = (
    "eJztXWtzo7i2/StUPvXUTWfwK8apOh8cmySe9iPXdrp77niKwkJ2uLHBB3D35J4z57dfPQ"
    "DzDhBiG1uVKgeEtkALIW2tvbX1r4u1rsCVedWGhgqeL264f11o8hqig8CVS+5C3mx26TjB"
    "kucrklXe5ZmbliEDC6Uu5JUJUZICTWCoG0vVNZSqbVcrnKgDlFHVlrukrab+cwslS19C6x"
    "ka6MIff6JkVVPgX9B0Tjcv0kKFK8X3qKqC703SJet1Q9J6mnVHMuK7zSWgr7ZrbZd582o9"
    "65qbW9UsnLqEGjRkC+LiLWOLHx8/nV1Pp0b0SXdZ6CN6ZBS4kLcry1PdlBgAXcP4oacxSQ"
    "WX+C6fq5V6sy7UrusCykKexE1p/k2rt6s7FSQIDKcXf5PrsiXTHATGHW4/oGHiRwqB13mW"
    "jWj0PCIBCNGDByF0AEvC0EnYgbhrOAWhuJb/klZQW1q4gVcbjQTMvrbHnYf2+BPK9QuujY"
    "4aM23jQ/tSlV7DwO6AxJ9GBhDt7OUEsMLzKQBEuWIBJNf8AKI7WpB+g34Qf5uMhtEgekQC"
    "QCoqsLh/cyvVDH3UxwFoAn64vvih16b5z5UXtk+D9vcgop3+6JbUXzetpUFKIQXcInRxZ7"
    "l48Xz2OGEug5efsqFIoSt6VY/LG760rq6DKbImLwlWuMa4fvbw8WSSrjw0rJD0xEFli3KY"
    "xzWm3KrLExpWWtVqrdas8rVroVFvNhsC744v4UtJA81t7x6PNb62+fbgA9eyusrSa7oCxf"
    "SbH47yxw87z7L5DBVpI5vmT92IaLDxYEaIlnQ4qgpphqOqED8c4Wt+YDUVvJDjDIh6ZcoJ"
    "ZSPNwN6IH9cboWEd1Vih/XwYRVHbrgmSPfRIsgZgCNGd9IHxvBi0++INh39n2p1Iz+j/ix"
    "w4X6eA+ToW5esgyHPVsJ4V+TUMcxeBE91YvTJB7QkJWeoaXuGD42y2Cfh121MxgM8/tyq0"
    "JNTGjAj9copqGg1RQCwOJfyTAiV7cDkOkKa9AWm461dbycQJCU2O9p1eLRMLTP8nEmj00W"
    "aH2RZiIL8JsgGXsVP2t7vUnXSuLrUwgC8m4uipf8PNtqBSAej3ei7MtNunSXuIE+eKwKNE"
    "fs7PtG5bvH8iiTUeJcrKNZhpvWHnQRyRvKDZFNAvaKHk+2/t4f1vJLesVCooWVgAUsRvdm"
    "5aCBD4+kx76tu3I3e3bzcRfxsN7+mT1XCqIDRQwb8j+fv7HikZzBX0C2so9z263zdasgwq"
    "DVyUgpI7D0/D+9unL6QYRW6RGlXs9GF74EnnZVRx/HROdvxodnac7OSmySQ3fRg7P30amp"
    "9esCXsC3b5FBQgELARKHnGrUq6iX/CvD84dKmmhCZ26o8IRetW11dQ1mImW165QEueI8GP"
    "GrbcKULRncXtaNT3Tftve4EJ1fBpcCsieAm6KJNq+eZZHi5KWauaZCD08nYS/hIO3VE8PY"
    "pjqd0d9NBX5jmZaXaaffa1J34Txzcc/Z+neVfTNO9qfPOuhpr3SjYtaaUv1Yj+umuPbdEN"
    "3C+ZpKGVdWicTNuDR1+Tx6obvlL1jZpOamjkdAvhvvWmDxw+5f5nNBSjRlGSDw+l6Jq8tX"
    "RJ039KsuKttpPsJPnpSQNiaCU5QoNMfpF+yQJe5CFmiagOykhbvdrtqCRv1m7yiS92u1Fy"
    "vli/JHuxB32x5OEzMN6eBmBCQ8KwQIxJWAuxxe++jOFKtqJ1Zw+l3aElHefr/ttpw07q7r"
    "V7OEUor6xnaWPoC3UF3wnJAynskZZVYlDAMwQv241kQKAbyjtB6dDCxqSsEoNiqOYLaicQ"
    "m9tQ+e9EZYxKe3QLKzEs9geElLdCPp6+viwxGPiDWa+hpshFNBFfYSVGZbVaS1tTXsICWk"
    "l/tX7CRaVrJwebBmRpJtICQgUP3IW2lzu70BK3m42sGpKq/VCtIj6nR1RaeZsMwcKA6JnM"
    "9ypuKYE41lbhTDHBs7zCZMZ7lbaOU06ZMXHqIG1kw1KBuinii3GReXQKLbWqvwOJ6LdFgU"
    "P02xLDskZ61zuxGKAiSo6AhB4SFoFDH5dT3nFmoeuoa5U1RcVczjvxuEOFdZyyyosJ6jgs"
    "aQ1NrHe+v9ewBrSkkn0wH+016VBJMc6THqYp2YfSx24xX8qT9KWUlwaE60gH6pQmP28Bh/"
    "a2morjweSGI/9m2uO497Xd+f2Gsw+wiX446U17X0XpQWz3pw83XDBlpg1GXbEv9QaP49FX"
    "cSAOpzdcKCmXDTzp5bk28Ga8DbwZNBKe5SKMwk2t2CMAt+GonuYtTwJXbo+eBB9mWy3Qk4"
    "BZPU/COBZh9cRqQdZB2SP09sh8JK9wb4NzyPboBzuM9J1uQHWpfYGvoYE53rp4nCjHacgo"
    "2ZB/uuqgtwGh6qFKQdrxdNqTTrsrXvx9mBVKfhtlhLYdMmLG69sRxtM3Ne4L7GlYxc5985"
    "rAzbZKowGwoyIQBO4fu3OlIbS4T9jdUQZeCezSCOrYt48Hgp0P56qhXHOBiIJapYaT6uAS"
    "n1UrxK2x0sAnDXBNL/1yFVSHjubBZhr624JFA5dcVwB1tqySyzyHH/lXc2v8gK+f1+jVoI"
    "e/Wiv4iWTlGjtqolzYL5OvcMFClIXgeITiJ7rknNzzCo+vXC/w89PKKA1cGKkSOuP5eVMQ"
    "BF+Ju2oJxMe0KTfws4vjLj5pCJylaq/o88A5IMTZmwtgV2KqG5aumhBXXOG5Coa5UifOre"
    "hXqc4F6r3ZoDAROOvufWXA8zvMGvM6N1nLq5XTlbsPNq9f8wQYhB55ky1yC77OVf7Tcitl"
    "P1IYH/ImIt4zfmTqyEseoi5Q0Obot9qqcy52stxyywYtUKFerU4T8jzWAleTl3Fx1UqrSp"
    "xlG/imVcjvsqP2hx+PbwkuAvRGqMGRd32NEaKOs07blWVSoyaBsyk0cMWqDYwJugG+1MKV"
    "m9dJyQJpBLQKvoey64juJtDP5u258R/e7s+jHv3JJs2HmjS/qFErFdLNlx3ZQ0+VR8PbUX"
    "vc7WGP9d3xTPsmil/6aM5M/6NOqNtDM2D8m2vSW7jjN+2vpRxz37AkmwI7jifq8tmSwDpi"
    "tgaBikaEmKWgXrngXI0KXtkFHCewScvBxE5v0O5/ql8Gp7sOxPUQjj8pHi/LjDj65BiOFz"
    "9l1czRHL1i70bxqNze84C4kLFCISmqPEfTJVN6RuDoRsRaT5/GFwI1oZiSTeZr1ea1qybg"
    "kyTFYILg7oeJrbVeCKgJxZwhqKY6X6FbvRvVpHLOEFb7y31GeQ0LaljpeWcnEFfUGYJrf8"
    "FFgPtGUWcIrvMhF4HuW2WdIbzyCujP+kqCP6L45WQ4g7JnDN+C+JBqIHOTjCzgjIGU1/o2"
    "ygEhHYo76TOEcK5iJ8zcLTFC/AxBNNf6Cx4iVurCtSpnGmIi5M8YRrA1jEiHonQoesTPEE"
    "SgLmUDWnj2ssEzxKjgTMk4RpdwhlA+U1OJpc9lAPSsMIalzxDCFXpoVZEgalNZ8QuIniF4"
    "qumfdCiqvNR0M4+jWXw5zPEsiLnL/rwD7+gyGNZBrDcGXGpy1Fj/FsJeyXy4HhVBz3wnme"
    "/kJfOdZL6Tp+Q7yQJ27Hnxlj++S4RDaSgATLxDaUTgmTQOpdSLkUaklAGJpdkivpgymOMY"
    "moA4HrYAv3PjxO6KQbfOKJfQooq2nTqpzydseDztqI9evUHcBCtVVKjCK4rjC4mLxn56AO"
    "zcAisCwC6T6KGAWwxoEk/GxhzLNJrA9tfjPrUfewGXRbsavAwuOXmjYu/R+ucK9Xa044VW"
    "iXsnWOycR5VrnpTfaOw8JZst4ijK150bOM9C/QVBgyful6ClVIJek8057yvUdpT0BJPxPQ"
    "9PfDBbLQXLAPxClCYpoFbhXUdR29PS9UZ1XCbtt4OeSsaVJz6VGNydDy59H7bTaAvWba9f"
    "nBvfDEdK5T6hVvsr6pZ+qACav+66lV9RU7SgocpXm9d83pG4zSMFCDVm5h15MO9Iz1uIVG"
    "BjlFef1KlHFjdfTUtfqUCaR2z/8wZP6hfNpRXuf+5UIK+C5uS5wQvKnh96CwQAptmXqy3Q"
    "zcy2jgjx88OQ+ScW4J+IbrZcvQI03iuZW2FQ9vya4LOyksCzvoIm0pj0iN2Q3rBuhMXPEM"
    "O5XAEZv2FX5jQ/4FqGD9jUtwbIHSp+J72/VRgXg/bwqU2I2tA2PfgC3qgH/59po874hkM/"
    "wWlsTJv8yE16GB98qnwwiyB+Ci82FOOK8fyXjOdnPH8Onv+IgtZ9JM0fwCWC5w8jF0/0R7"
    "2zVKEjKGMMq5WICA2ghde0K9eEzQWgHg7aQHaxwkwv5tev5VZiHAaHHG985mmwgMbnSmTU"
    "iEM/E7YtfKb3wtR1FQrczHmuC8J1C4EnsblyJ0ZFnRgiWoDEAoD1AGWO73zFJXPxbvQLO1"
    "jB7plpAAaP4SQ95/4LrVastBMHgpo+aKQNuemB2FdlHGiCxERznvK/uM6D2Pny9Ch1xr2p"
    "OO61nStValy54mi4CJyqeAJ8KC03VAWxeHhLpTjmMAMoqgllyk2xeAnHYBHwvJA8U0WP+K"
    "GjJjz8/iiOpzhmIN66z3s207q99q04FSc3nHOUZ/ZYqaaJmFBN2JM4OIFco49Gzx2vYie9"
    "z3k67gaipuk43Y7HiPdE9Pc5N6FeKNcLSDN/r8RP4CuhGbwJkDqa2czjCJ0fL7eCP2DM/u"
    "5vt1dX+NBdRX/07YZDP6idtp+mpL+wD2baQ+/+AXUf6DdPC00TSDQ+jmgojOgCKYq6EaHr"
    "/zYZDeOsQK5IkH1AWij3b26lmsfZTBOgw9X1MQwOZp8G7e9BODv90W2QOsAF3IbWCSOFPU"
    "+0mpDgYXfTTN8PfPDG8Kq22VqSqckb81mPYM7iG21Y8l1t97h8DD6k8TLq+SQYyjD17HcO"
    "zExWRoqXS0/Zy4wobm/EzIBHijOeOAlxxsIXjS5j4Qtg4eM7hQLwK/GmqUEgI3u8tyH1j0"
    "wFQJp1y9XjMWEEEY0ctH2ITsQpN3zq9w8bTxtvRxkbS9veq/LNONrO7pipDCGpnOqxhcBJ"
    "mVcX1LbQrGMCX1jQKNTXeMXAvKbQaxDinA0Si7nSEEiasKAxl8mqB9dYwWF+XxAa3Kex+N"
    "+fu+3Jw2eer/yH56v0tjzfiI6xXYoHp8s1fOsTQEugMax3sZgFSNc50OjW0DX8zOyo0fZ6"
    "CJ+Fx1544F2u4aBQJUsoiMmCv6aRtfEKD9BoKrvlDa5h5cr3HC5ktuUD1R2vEXFCTSt4QQ"
    "eADScidXhVCF1oovDzOg17HQOeLxa51/ZlW1h2qz/QyL1bcpIUmtwT0JvE+K7StS7Xc54G"
    "qPZlzrPCAn1XtIe8JHu9mVuDGVcObFzxvpJchKlH/tCc6W1/NOpKj2NxMnkaizec/3ym0f"
    "P7/lNnNHEv26czrd3vjB5G/RvOPphp4ndx3OnhrM7RTJtMxcfJDUf+zbTOaNjt2eysc4iD"
    "YPfuH6Y4CDb+j87b/S9St/07knMPcUljcXg/fbCv+E7R1d502hveSw+jpzG+6j1FV/ui+I"
    "hS8T9Ur7HY/nLXnqBbuoe0/Ild8CSXMan4UNE/5NU2oqkl+sy6Mica2rjCX1ZTe80SMKp5"
    "EKwWAuFRUe65EESPHrNbXcyk3s5fSgK9+C/YO2yHW2EiqxsQLSetWxIa16l2Io+7huuIwF"
    "YJRiU7fyk/hQafzpiUZE0KfQ3MxHGiJg7mXX8SL5Z51zNe/wjI0yPdgRDT0us11BQ51pPc"
    "n+My0ZPcl/fjd/32MUvo5i4NYckGEmJhPA7KK3lfSB5eySt/aF6p2+71f5faHUr0eM9m2k"
    "Bs96V2fyqOh228EfgNF0zBfFB7+iCOpWnvEZNC7slMG/cmXyTx+2O/jfPi0oMpzpZq0lh8"
    "HI2nzs5q9mkeVqd4D9XdBxepK0V/UT6hkw/YYsnWNsJHMuViZ1d6j07Uj+IQb+l3Ef4c7C"
    "s3nH0w0x7Ho444mdBE9xjTo4PHvjgVu5getQ9n2h36gHAS/Z+rCRe+L6Almy+ReuHTU68b"
    "14BdkcBr2W5V5QoLHuW0OAE6gluNfvpevZvUJTDz1TUrMkz7FP4V5/e1EykJg5A07xG/T3"
    "1TnpDHpDvt6Y+G9072oBtlVEyETL7UHhHmS53ojhpY6Zh5FhgtX4jf4imphD6qeJUZZY8Q"
    "gzYeWjz9ykTdOgIl6Xk/eh3AxtDXGyvPyoqwZCkhraWBtBYPaS0EqQEt4xUBFbkZU3yv6p"
    "faH7/Gv/ubr1bqzbpQu667n7qbkvSFs5jtJ0o2MyvCib5YZkVgVoRyWxG8aMpL6Do4B1pv"
    "hug8/dX6CRdlu1QfnbZTTGgezzJnCBWcKR61kQanOvpJEdnIZym585RcLhgzmJq8zSXCzh"
    "RoTfFGptVqLfmb8AfbmBZIwdoaoWgwl5w/dDwLFLOngeIyweZ0FITDKY3KvjgPuw8hjw3D"
    "I87MeXHmPPv+X3s0QJDnBJXdvpfEwa3YpbYX3ykOZtOe3o6mUns4+SaOcSgb7/ku2A2JTO"
    "s5OQ4D4p7prENo0nuJa2HpLzAq7GL8EBMQO0v6Rd9aucALyZ0lekAGz1AiChC2imRGMVb+"
    "jNHExEleJAOyZ4kiNC11TRRyoJsWmjBE6ISJK2aiCzjZ1TPXqVfPqKZkbgGAZhR98MamrR"
    "7BPe6F68502KatjCfetwHA7xOb3eUgSpzNUo8tbs8pg3s0xPzxcJ+XKXn5XUCU+C6hAPzC"
    "PvqlRTKyvzuqIDMx1P2bSye8JH/aJRSSY3NIH4uGBkQHLeAGAaGx4p1gJDRk/LVMoo+0eD"
    "fYPBCaFTus+ic7sH2l8rl1yeHILMO78We+0vqFxDmhoedRf0Ij2wt8hfwKdJfb2QUustkk"
    "m9bKAt2WlyOh8HHYkJZQj4xEU5LHfttewLj/Q3H/aH7xDFebxTaCR3xrYuIR3OPE5MMmdg"
    "VOTJBmbsa5x6VZw+NIH9ZF7mI4mkp3vekNZx/gYC9jsd39XeqOCJvuO51p09FIQvPf7g3n"
    "HM20b+PR8F7qjIZTcYh5e+/pTBthI8ANR/7l4tRraTj1WjynXmNL089kTsmcyk7ixTKnsr"
    "0SA0fDxJywfnY0XMFpOvGF57XpWQXHOe2jOIW9t+riKIVo5N/FEiD1eIVVOziF681KJvcJ"
    "EQThTJdJ3ABwskuWnf/j3d/YdPZQ01lLtaJiesd7xLgC5fSIqaSKzlVJiM5ViYjOhSq81I"
    "3XvPNXr/yhndZw4FAaPhTHE53iySb5FxeldCxOOw80+Cc6mGl9cTKR3BCn3rNwvNLhSJoM"
    "Rl/IzHh3nGdaW/wqMxsnCc9QTGmDBtOfEEZ4Zcd2RfEFlEyBZsvP2IQyzBSEdPA0i0Jc3e"
    "Kdi0JclaZUVqgP3a35UVaNKO2PpCcqfBuUg6l4p6viqdoP1YIIQSWTohcQK0Yv+XDEA5vU"
    "CmmUvaqQsE2tEFrRjz4X6QXGKHvRWHplCjFR7BfH4t3ITzxOVbvTER9JOCrnCKnPwy5OIP"
    "/yqLhpmnJ8Qw41YxkAuMmnjQVEC1DHjspf9Zi0L6fazFAT/5Wcil4dMtSw+dJJvNfwB7uR"
    "DUvLYYTzyzEX0kQzHKqfaeUAOShZMrbmsOY3Fzxmg4toSm9vDGl/4ftD73jYkSB4/s4us3"
    "MuI532QDrtIEmyO6a0NzIO6nQ5KGZmLMDMmNsUxUxQHt7JsMyMEeR9QqceQR5qSlZ8PCLv"
    "ROeoeKDTCK+PA858FSNYS3oBM5Q02kx0DP33spatFN1gK7YTbAW7QNTUchEiXjnGVx6Yr2"
    "S81onyWoyIPokXGyaiQy6hmVm12CIYi5nAYjr93fw1O+BB0ZKp/HtGmljos/PxKiPjs5PE"
    "u6bJWOKoL/VtmjjcmxaAZOQ6gaNrwalRjRtwUoTO2Ng+c+8E1HG9Ky2Gnv7tHfw7JvJVoG"
    "5kfPdw/5qHgX/cFVmubz/wFUM75kYBkHRwYSUDYy+mCW9bSbJSBNpUmgVSwZZdrPHiD8+d"
    "6EforOn7k9k1jsSuUUJCsDf82pvaZJ6fEbSv3HD2wUz7bdQb4gT6Hy/uuZviRT13uTaETY"
    "Lf4QKbsVxg89jMIQfT3guzhvyvrmq56BqfIONTGZ/KaDfGp7IXm51PzU+jMlLvSIO0njS6"
    "Saye192rKCrqOPHOzkGlJfZY+Br4AeFrPoBVoHRLEp/gEjJpmIQdFbQvDuHS5p+QkoCKZY"
    "zCsTAKnpcSqfPF6QVeqVP3UWMTnpPQiyNmskwxZopxKdFlinEW7Y4pxqemGN/pul9R9KYn"
    "KsELlIMt/TldhZb8D0Ecv/LHyV/ShT+pYqVUEoKlVCKipUDjB3oEyVT/LwLKxA3mgqInu7"
    "VcNfXWcg4kqAoR84eUlttAGQfed+D+hrufaYP+DTfo57HMVlO02Wpsi62GttldKGbmeFM+"
    "oVJGm/qINX9kwJRQDXPsW7wTY3DacL4AOQLHxB7UEWE95wWQjbkpLTMC6JFiGF6Y26VsZM"
    "bQI8UwvDB1Rd2upXVmFL1yDMeLjaFbUNUyt0afHMPxYiFbmTF0ZRh+jM8/JT4/xISmWSOw"
    "hvLqnZ7wA3jcX0vyWgAMANXXC4Ch7+j95cHiI7lJ0jIiuEmnxcRzk26z/FBu8g8vqYv7Mw"
    "33Z38yyvJgEbPXqCFJWyPTlNsnVE7yssrX00QZxtniySByMRC1w2nTGUd3r1w5x/aSjOXp"
    "3MzlMu5yczEQ25QT9VOmOPmGw78zrTvuDb/ccOQfOhMnE3E8Ref0IA+hWvBSlxIuM8oSLv"
    "1xPOogrGmiexwXkuiu3evjJPo/z9uppGMWE4jF4AsyoGW8Isi3WkQnlxBq1ie1P68K/t0j"
    "dGFrkCzZfIl0RXl66nVj1m/tRAKQbbeqcoUFj1n5jcKF7k9Fe3dvv03qEmUR+AENM3IDxr"
    "dsAh7Bwxqtcuooxe9FAWRNUbEaEdHB/jYZDeNYba9UUDtRgcX9m1up5nEuJEyAENfYp5E4"
    "0H0atL8HUe30R7fBJosLuA0SjboRvV1oMs24k3o3SZZvEKtc8eEBrEiarHpZSc2SaVt0Ox"
    "gZRCG+mfqEWCtNbKWMhjwhGpKtozy5FxsiTbHrYGY3Zo9QuZb9Mx/xkqOb4CPO3JvTujcH"
    "v/8CUHN8lI/uw08LmqdL84E2Rv3ruNeZFuYUvoM+xiPNsVSNNDjV0c9J26symqBoLWPsUC"
    "4EycYoj4mQucufpO3pvNzlP4DNYZO4U9D12STuRF8sm8TtcxJH1IV8AcRDogzoBKCJcpYV"
    "Yo9QMbPl01GREubKbNaXPOuLjmm9+5z3xzMcL3ahzi1zfOvwvNnfGYRRdubEKTFO6c+69z"
    "4gLcSezi3FQvV3Lz7vOPbYi5hV6LsMl28tR5f8xl020y7tMHJ5tDPt/S6mLH6efSxrfPfN"
    "WHzIstRjWuB/XF6y5V7hXxyWx7bEny2kZgup2ULq0mPIFlKzhdRHhCNbSP3OcYUZv07BRs"
    "KMXyf6YkPGL+ft5LDPhESZfSaDv50LHmPDI5pSAWx4cewumq9bA2ia8jKS2/Vevnwj2r4l"
    "rWnOdLzuxWwLQKM5284VvsmhfzWen22V60adq6D/lVqd+wc5aggt7pO8Ua/WClepfa5d4t"
    "86+W2g3+qvlWskLoM5EgdCpfHLFVfDh80mQOmgBdDJnG8J6Fdu1t0kcA34S3KmKEh8AdAv"
    "aCg8Lkogko26gJ8LLOq4NKF+FaQGSlqFtEETcF5nQ0TGoh+CRY9dvxnPAsev3ywFl167Tk"
    "Gl1YI6xY5Lw5f8ajuqhRm9Pi4eRK9MOZn0WiomvZbApNfCTLqsmT+jXOmn8K+YL34nURYY"
    "k9Rf8fvUp/mG1sW52m9/NLx3sgcXy/kxfdbRfZAKbsa10LfZ9EARBw6XO3qaSqM7adIZPY"
    "o3nL61JH0hmUDfwJk2ELu9Dg4NsYaKCuTVTBuOJPFrrysOOyizpkvwh6pAVMmZ1h5Ovolj"
    "qfMgdr5ITlgC2p7ojj7SQlZXUMnF16f5OKrx30a15ORA0V34qUwhI7gBtlCLLdQ6voVa+5"
    "ws/v3/vm9IWQ=="
)
