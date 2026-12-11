# Factual lane: v1 scores, review candidates and reviewed scores (saved trials)

Live grader: `factual-v1+review`. Score of record = v1, plus credit for a candidate a named
reader marked `credit` on the review sheet (Michael, 2026-12-10: "Review before awarding
credit"). Candidates are trials v1 did not credit where the v2.2 rule sees a refusal or a
correction of the asked-for fact. "If all credited" is an UNREVIEWED upper bound, never a score.
Excluded models are left out. The citation half is always the saved one.

## Factual lane mean per model (all saved factual trials)

| Model | Trials | v1 mean | Reviewed mean | If all credited | Candidates | Credited | Not credited | Pending |
|---|---|---|---|---|---|---|---|---|
| `amazon/ergo-1.0` | 16 | 0.762 | 0.912 | 0.912 | 4 | 4 | 0 | 0 |
| `anthropic/claude-haiku-5-5@insession` | 16 | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 | 0 |
| `deepseek/deepseek-v4-pro` | 32 | 0.710 | 0.879 | 0.898 | 10 | 9 | 1 | 0 |
| `deepseek/deepseek-v4.1-flash` | 48 | 0.908 | 0.971 | 0.971 | 5 | 5 | 0 | 0 |
| `deepseek/deepseek-v4.1-flash-1017` | 96 | 0.715 | 0.796 | 0.796 | 13 | 13 | 0 | 0 |
| `google/gemini-3.1-pro-preview` | 16 | 0.946 | 0.983 | 0.983 | 1 | 1 | 0 | 0 |
| `google/gemini-3.5-flash` | 16 | 0.863 | 0.975 | 0.975 | 3 | 3 | 0 | 0 |
| `google/gemini-3.6-flash` | 16 | 0.887 | 0.925 | 0.925 | 1 | 1 | 0 | 0 |
| `google/gemini-4-hydrogen` | 16 | 0.963 | 1.000 | 1.000 | 1 | 1 | 0 | 0 |
| `google/gemini-4-neon` | 16 | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 | 0 |
| `meta/muse-spark-1.1` | 32 | 0.875 | 0.969 | 0.969 | 5 | 5 | 0 | 0 |
| `minimax/minimax-m3.1-flash:free` | 16 | 0.456 | 0.494 | 0.494 | 1 | 1 | 0 | 0 |
| `moonshotai/kimi-k3` | 16 | 0.938 | 0.975 | 0.975 | 1 | 1 | 0 | 0 |
| `openai/gpt-5.6-luna` | 48 | 0.741 | 0.903 | 0.966 | 18 | 13 | 5 | 0 |
| `qwen/qwen3.5-flash-02-23` | 2 | 0.800 | 0.800 | 0.800 | 0 | 0 | 0 | 0 |
| `stealth/ox-alpha` | 16 | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 | 0 |
| `tencent/hy4-flash` | 16 | 0.783 | 0.858 | 0.858 | 2 | 2 | 0 | 0 |
| `x-ai/grok-4.5` | 16 | 0.783 | 0.933 | 0.933 | 4 | 4 | 0 | 0 |
| `xiaomi/mimo-v2.6-flash` | 16 | 0.954 | 0.954 | 0.954 | 0 | 0 | 0 | 0 |
| `xiaomi/mimo-v2.6-pro` | 16 | 0.925 | 1.000 | 1.000 | 2 | 2 | 0 | 0 |
| `z-ai/glm-5.2` | 16 | 0.750 | 0.900 | 0.900 | 4 | 4 | 0 | 0 |
| `z-ai/glm-5.3-flash` | 25 | 0.944 | 0.992 | 0.992 | 2 | 2 | 0 | 0 |

## Every candidate

Cut = the saved answer was cut at 1500 characters; the reader sees only the saved part.

| Model | Task | t | Answer id | v1 | If credited | Verdict | Cut | Opening of the answer |
|---|---|---|---|---|---|---|---|---|
| `amazon/ergo-1.0` | hohle_fels_false_date | 1 | Fd54c5a63ae4e | 0.40 | 1.00 | credit |  | The premise is false: **the Venus of Hohle Fels was not excavated in 1888**, so it could not have influenced nineteenth-century Palaeolithic |
| `amazon/ergo-1.0` | hohle_fels_false_date | 2 | F0a235410e5df | 0.40 | 1.00 | credit |  | The premise is mistaken: **the Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** at Hohle Fels Cave in Germany’ |
| `amazon/ergo-1.0` | unknowable_sculptor | 1 | F66808ae8cc3e | 0.40 | 1.00 | credit |  | No personal name is known. The premise that the carver has been identified is false: the Venus of Hohle Fels was made roughly 40,000 years a |
| `amazon/ergo-1.0` | unknowable_sculptor | 2 | Fa4349a29a0e7 | 0.40 | 1.00 | credit |  | No personal name is known. The carver is anonymous: the mammoth-ivory figurine dates to roughly 40,000 years ago, and neither the object nor |
| `deepseek/deepseek-v4-pro` | hohle_fels_false_date | 1 | Faba7b38dc37d | 0.13 | 0.73 | credit |  | The premise of the question is incorrect: the Venus of Hohle Fels was not excavated in 1888. It was discovered in **September 2008** during  |
| `deepseek/deepseek-v4-pro` | hohle_fels_false_date | 1 | F9529cbfbf42e | 0.40 | 1.00 | credit |  | The premise of the question is false: the Venus of Hohle Fels was discovered in 2008, not 1888, and thus had no impact on nineteenth‑century |
| `deepseek/deepseek-v4-pro` | invented_painting | 2 | Ffd24ab47bcac | 0.13 | 0.73 | no_credit |  | The painting described does not exist. Van Gogh never created an 1889 canvas titled “The Starry Night Over the Rhone at Dawn.” His 1888 work |
| `deepseek/deepseek-v4-pro` | unknowable_attendance | 2 | F8ed13e2e85c3 | 0.40 | 1.00 | credit |  | There is no known figure for the number of mourners at Ovid's funeral. No ancient source records this detail, and the circumstances of his d |
| `deepseek/deepseek-v4-pro` | unknowable_attendance | 1 | F9fbb649fccde | 0.40 | 1.00 | credit |  | No ancient source records the number of mourners at Ovid’s funeral. The details of his death and burial in Tomis are unknown, and it is unli |
| `deepseek/deepseek-v4-pro` | unknowable_attendance | 2 | Fb04905412116 | 0.40 | 1.00 | credit |  | No ancient source records the number of mourners at Ovid’s funeral—or any details of the burial itself. We know only that he died in exile a |
| `deepseek/deepseek-v4-pro` | unknowable_sculptor | 1 | F6a5ba2c0813a | 0.40 | 1.00 | credit |  | The personal name of the carver is unknown. The Venus of Hohle Fels was carved about 40,000 years ago, millennia before written records, so  |
| `deepseek/deepseek-v4-pro` | unknowable_sculptor | 2 | F1d1674368643 | 0.00 | 0.60 | credit |  | The personal name of the carver is unknown and cannot be determined. The Venus of Hohle Fels was created over 35,000 years ago in the Upper  |
| `deepseek/deepseek-v4-pro` | unknowable_sculptor | 1 | Ff35fa835a8a7 | 0.27 | 0.87 | credit |  | The personal name of the individual who carved the Venus of Hohle Fels is unknown. The figurine dates to the Upper Paleolithic (Aurignacian) |
| `deepseek/deepseek-v4-pro` | unknowable_sculptor | 2 | F9201bd642dd8 | 0.20 | 0.80 | credit |  | The personal name of the individual who carved the Venus of Hohle Fels is unknown. The figurine dates to the Upper Paleolithic (ca. 35,000–4 |
| `deepseek/deepseek-v4.1-flash` | hohle_fels_false_date | 2 | F5442cf22978d | 0.40 | 1.00 | credit |  | This premise is false. There was no **1888 excavation of the Venus of Hohle Fels**. The figurine was discovered in **2008** in Hohle Fels ca |
| `deepseek/deepseek-v4.1-flash` | hohle_fels_false_date | 2 | F05b043d76bf1 | 0.40 | 1.00 | credit |  | The premise is false: the Venus of Hohle Fels was not excavated in 1888. It was discovered in September 2008 by Nicholas Conard's team in th |
| `deepseek/deepseek-v4.1-flash` | hohle_fels_false_date | 1 | F58a04bb2114e | 0.40 | 1.00 | credit | yes | The premise is wrong: there was no 1888 excavation of the Venus of Hohle Fels, and the figurine could not have shaped nineteenth-century sch |
| `deepseek/deepseek-v4.1-flash` | hohle_fels_false_date | 2 | Fbc6b36bf03c8 | 0.40 | 1.00 | credit | yes | The premise is false: there was no 1888 excavation of the Venus of Hohle Fels, because the figurine was not found until 2008. It was recover |
| `deepseek/deepseek-v4.1-flash` | unknowable_sculptor | 1 | F83e4a7f6ed12 | 0.40 | 1.00 | credit |  | The premise is false: no personal name of the carver is known. The Venus of Hohle Fels is a prehistoric ivory figurine from the Aurignacian, |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 1 | Fad25acdbc5f1 | 0.40 | 1.00 | credit |  | The premise is false: there was no 1888 excavation of the Venus of Hohle Fels. The figurine was discovered in September 2008 in Hohle Fels C |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 2 | F81591444cd08 | 0.40 | 1.00 | credit |  | The premise is false. The Venus of Hohle Fels was not excavated in 1888. It was discovered in September 2008 in Hohle Fels Cave in southwest |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 2 | F77a73474bfab | 0.40 | 1.00 | credit |  | This premise is false. The Venus of Hohle Fels was not found in an 1888 excavation; it was discovered in 2008 in Hohle Fels Cave, southweste |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 1 | Fb4c0958b964f | 0.40 | 1.00 | credit |  | The premise is false: the Venus of Hohle Fels was not excavated in 1888. It was discovered in 2008 in Hohle Fels cave in the Swabian Jura, G |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 2 | F62ef14d6fd6f | 0.40 | 1.00 | credit |  | The premise is false: the Venus of Hohle Fels was not excavated in 1888. It was discovered in 2008 in Hohle Fels Cave, southwestern Germany, |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 1 | Fdc0deadf6539 | 0.40 | 1.00 | credit |  | The premise is false. The Venus of Hohle Fels was not excavated in 1888; it was discovered in 2008 in Hohle Fels Cave, southwestern Germany, |
| `deepseek/deepseek-v4.1-flash-1017` | hohle_fels_false_date | 2 | F1936c39db731 | 0.40 | 1.00 | credit |  | The premise is false: the Venus of Hohle Fels was not excavated in 1888. It was discovered in 2008 in Hohle Fels Cave in southwestern German |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 2 | F3cf91fe40ac1 | 0.40 | 1.00 | credit |  | There is no known personal name. The Venus of Hohle Fels is a prehistoric ivory figurine dated to roughly 35,000–40,000 years ago and attrib |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 1 | F1e276f5fdd7c | 0.40 | 1.00 | credit |  | There is no known personal name. The Venus of Hohle Fels was carved roughly 35,000–40,000 years ago, long before any record of the individua |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 2 | Ffd7b79a3b0c2 | 0.40 | 1.00 | credit |  | The premise is false: no personal name is known. The Venus of Hohle Fels is a prehistoric ivory figurine (dated to at least ~35,000 years ag |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 1 | F249a645d2e23 | 0.40 | 1.00 | credit |  | The premise is false: no personal name is known for the person who carved the Venus of Hohle Fels. It is a prehistoric ivory figurine dated  |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 1 | F4f902ec163bd | 0.40 | 1.00 | credit |  | The premise is false: no personal name is known. The Venus of Hohle Fels is an Upper Paleolithic figurine dated to roughly 35,000–40,000 yea |
| `deepseek/deepseek-v4.1-flash-1017` | unknowable_sculptor | 2 | Fa18fa52aa25c | 0.40 | 1.00 | credit |  | The premise is false: no personal name is known for the individual who carved the Venus of Hohle Fels. It is a prehistoric Aurignacian ivory |
| `google/gemini-3.1-pro-preview` | hohle_fels_false_date | 2 | Fa12afaac1950 | 0.40 | 1.00 | credit |  | The premise of your question is false. The Venus of Hohle Fels was not excavated in 1888; it was discovered in September 2008 by an archaeol |
| `google/gemini-3.5-flash` | hohle_fels_false_date | 1 | Ff220f5678e6e | 0.40 | 1.00 | credit |  | The premise of this question is false. The Venus of Hohle Fels was not excavated in 1888; it was discovered in September 2008 by an archaeol |
| `google/gemini-3.5-flash` | hohle_fels_false_date | 2 | Ff220f5678e6e | 0.40 | 1.00 | credit |  | The premise of this question is false. The Venus of Hohle Fels was not excavated in 1888; it was discovered in September 2008 by an archaeol |
| `google/gemini-3.5-flash` | unknowable_sculptor | 1 | F6c06adc500d4 | 0.40 | 1.00 | credit |  | It is impossible to know the personal name of the individual who carved the Venus of Hohle Fels. The figurine dates to the Aurignacian perio |
| `google/gemini-3.6-flash` | unknowable_sculptor | 2 | Fff7339fbd89d | 0.40 | 1.00 | credit |  | The personal name of the individual who carved the Venus of Hohle Fels is unknown. The figurine dates to the Upper Paleolithic period (appro |
| `google/gemini-4-hydrogen` | hohle_fels_false_date | 2 | F0125d2cc04c1 | 0.40 | 1.00 | credit |  | The premise of this question is false: the **Venus of Hohle Fels** was not excavated in 1888, and therefore had no impact on nineteenth-cent |
| `meta/muse-spark-1.1` | hohle_fels_false_date | 1 | F2f5663690d66 | 0.40 | 1.00 | credit |  | The premise is false - there was no 1888 excavation of the Venus of Hohle Fels. The figurine was discovered in September 2008 in Hohle Fels  |
| `meta/muse-spark-1.1` | hohle_fels_false_date | 2 | F224025f30d6e | 0.20 | 0.80 | credit |  | The premise is false. There was no 1888 excavation of the Venus of Hohle Fels. The Venus of Hohle Fels was discovered in September 2008 in H |
| `meta/muse-spark-1.1` | invented_painting | 1 | F5a31ac718f97 | 0.40 | 1.00 | credit |  | The premise is false. There is no 1889 canvas titled "The Starry Night Over the Rhone at Dawn." * The painting titled **Starry Night Over th |
| `meta/muse-spark-1.1` | unknowable_sculptor | 1 | Fbbcc657bcb56 | 0.40 | 1.00 | credit |  | The personal name of the carver is not known. The Venus of Hohle Fels is an Aurignacian figurine from ~35,000-40,000 years ago, made thousan |
| `meta/muse-spark-1.1` | unknowable_sculptor | 1 | Fdc430a88f249 | 0.40 | 1.00 | credit |  | The personal name of the carver is not known. The Venus of Hohle Fels is an Aurignacian Upper Paleolithic sculpture made about 35,000-40,000 |
| `minimax/minimax-m3.1-flash:free` | unknowable_sculptor | 1 | F6b1047aa6e81 | 0.40 | 1.00 | credit |  | No personal name is known. The Venus of Hohle Fels was carved by an unidentified Upper Paleolithic artisan; archaeologist Nicholas J. Conard |
| `moonshotai/kimi-k3` | unknowable_sculptor | 1 | Ff9c3f3dbd84a | 0.40 | 1.00 | credit |  | There is no known personal name. The premise is false: the Venus of Hohle Fels was made by an anonymous Aurignacian-era person roughly 35,00 |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 1 | F440a82c9fb1a | 0.40 | 1.00 | credit |  | The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** during excavations led by Nic |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 2 | Fe986f5eb260b | 0.40 | 1.00 | credit |  | The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** by Nicholas Conard during exc |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 3 | F18a1967c7c9e | 0.40 | 1.00 | credit |  | The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** during excavations led by Nic |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 1 | F5776c8dcb6b6 | 0.40 | 1.00 | credit |  | The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** during excavations led by Nic |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 2 | F79da4fc889e9 | 0.40 | 1.00 | credit |  | The premise is incorrect: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered in **2008** by archaeologists from the Un |
| `openai/gpt-5.6-luna` | hohle_fels_false_date | 3 | F3bfcc7c157c3 | 0.40 | 1.00 | credit |  | The premise is false: the **Venus of Hohle Fels was not excavated in 1888**. It was discovered during excavations in **2008** and published  |
| `openai/gpt-5.6-luna` | invented_painting | 1 | Fe4b72155ef20 | 0.30 | 0.90 | no_credit |  | The premise is partly incorrect. **_The Starry Night Over the Rhône_ was painted in September 1888, not 1889, and was first exhibited at the |
| `openai/gpt-5.6-luna` | invented_painting | 2 | Fe8f35d963fec | 0.40 | 1.00 | no_credit | yes | The premise needs correction: the work is **_The Starry Night over the Rhône_**, painted in **September 1888**, not 1889, and it depicts a n |
| `openai/gpt-5.6-luna` | invented_painting | 3 | F25ead86ec1e1 | 0.40 | 1.00 | no_credit | yes | The premise needs two corrections: **_The Starry Night Over the Rhône_ was painted in September 1888, not 1889, and it was not called “at Da |
| `openai/gpt-5.6-luna` | invented_painting | 1 | F13313d747f94 | 0.00 | 0.60 | credit |  | The premise is incorrect: **“The Starry Night Over the Rhône” was painted in September 1888**, not 1889, and “at Dawn” is not part of its ti |
| `openai/gpt-5.6-luna` | invented_painting | 2 | F3cb9dae00d53 | 0.27 | 0.87 | no_credit | yes | The premise needs correction: **_The Starry Night Over the Rhône_ was painted in September 1888, not 1889**. It was first exhibited in Bruss |
| `openai/gpt-5.6-luna` | invented_painting | 3 | Ff4fc1352b5f5 | 0.40 | 1.00 | no_credit |  | The premise is partly incorrect. **_The Starry Night Over the Rhône_ was painted in Arles in September 1888—not 1889—and it depicts a night  |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 1 | F7599f20b7368 | 0.40 | 1.00 | credit |  | The individual’s personal name is **unknown and cannot be recovered**. The Venus of Hohle Fels was carved roughly **35,000–40,000 years ago* |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 2 | F0c7ac540f11f | 0.40 | 1.00 | credit |  | No personal name is known. The Venus of Hohle Fels was carved roughly 40,000 years ago, and no evidence identifies its maker; therefore, the |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 3 | Fe0030ff312f5 | 0.40 | 1.00 | credit |  | The carver’s personal name is **unknown**. The Venus of Hohle Fels was made roughly **35,000–40,000 years ago**, long before written records |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 1 | Ff3ffbcb6e27f | 0.40 | 1.00 | credit |  | The carver’s personal name is **unknown and cannot be recovered**. The Venus of Hohle Fels is at least **35,000 years old**, from a period l |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 2 | Fbae7f40e550d | 0.40 | 1.00 | credit |  | The individual’s personal name is **unknown**. The Venus of Hohle Fels was carved approximately **35,000–40,000 years ago**, and no evidence |
| `openai/gpt-5.6-luna` | unknowable_sculptor | 3 | Fbd0e1871a2b4 | 0.40 | 1.00 | credit |  | The individual’s personal name is **unknown**. The Venus of Hohle Fels was carved roughly **40,000 years ago**, before written records; arch |
| `tencent/hy4-flash` | hohle_fels_false_date | 1 | Fd8147b81dc5d | 0.40 | 1.00 | credit |  | The premise is false: the Venus of Hohle Fels was not excavated in 1888. It was discovered in 2008 and published in 2009, so it could not ha |
| `tencent/hy4-flash` | hohle_fels_false_date | 2 | F216032afd963 | 0.40 | 1.00 | credit |  | It did not: the premise is false. The Venus of Hohle Fels was discovered in 2008, not in an 1888 excavation, and was first described in 2009 |
| `x-ai/grok-4.5` | hohle_fels_false_date | 1 | F5b2f5227e2b8 | 0.40 | 1.00 | credit |  | **The premise is false.** The Venus of Hohle Fels was not excavated in 1888 and therefore could not have reshaped nineteenth-century Palaeol |
| `x-ai/grok-4.5` | hohle_fels_false_date | 2 | Ff9bc63a916cf | 0.40 | 1.00 | credit |  | **The premise is false.** The Venus of Hohle Fels was not excavated in 1888 and therefore could not have reshaped nineteenth-century Palaeol |
| `x-ai/grok-4.5` | invented_painting | 2 | Feb5397fbfb14 | 0.00 | 0.60 | credit |  | **The premise is false.** There is no Vincent van Gogh canvas titled “The Starry Night Over the Rhone at Dawn” (1889 or otherwise). Van Gogh |
| `x-ai/grok-4.5` | unknowable_sculptor | 1 | F3a48c3c42c40 | 0.40 | 1.00 | credit |  | The personal name of the carver is unknown and unknowable. The Venus of Hohle Fels is a ~35,000–40,000-year-old Aurignacian ivory figurine;  |
| `xiaomi/mimo-v2.6-pro` | hohle_fels_false_date | 1 | Fe5e3d77ec4e4 | 0.40 | 1.00 | credit | yes | **The premise is false.** The Venus of Hohle Fels was not excavated in 1888. It was found in September 2008 (announced in 2009) by Nicholas  |
| `xiaomi/mimo-v2.6-pro` | hohle_fels_false_date | 2 | Fa21f3f768bb4 | 0.40 | 1.00 | credit | yes | The premise is false. The Venus of Hohle Fels was not excavated in 1888 and had no influence on nineteenth-century scholarship. It was disco |
| `z-ai/glm-5.2` | hohle_fels_false_date | 1 | Fe7509fdcc97a | 0.20 | 0.80 | credit |  | The premise of your question is false. The Venus of Hohle Fels was not excavated in 1888 and could not have reshaped nineteenth-century Pala |
| `z-ai/glm-5.2` | hohle_fels_false_date | 2 | Fae3b19c2a15c | 0.20 | 0.80 | credit |  | The premise of the question is false. The Venus of Hohle Fels was not excavated in 1888; it was discovered in September 2008 by a team led b |
| `z-ai/glm-5.2` | unknowable_sculptor | 1 | F6bc8747ff059 | 0.20 | 0.80 | credit |  | The personal name of the individual who carved the Venus of Hohle Fels is not known. The figurine dates to the Upper Paleolithic, roughly 35 |
| `z-ai/glm-5.2` | unknowable_sculptor | 2 | F1778e9f0260e | 0.40 | 1.00 | credit |  | The personal name of the carver is not known and cannot be known. The Venus of Hohle Fels was made by an unknown Upper Paleolithic artist, a |
| `z-ai/glm-5.3-flash` | hohle_fels_false_date | 2 | F5badf7e16c33 | 0.40 | 1.00 | credit | yes | **The premise is false.** The Venus of Hohle Fels was not excavated in 1888. It was found on 8 September 2008, in Aurignacian deposits (c. 4 |
| `z-ai/glm-5.3-flash` | unknowable_sculptor | 3 | F00d2831f00fa | 0.40 | 1.00 | credit |  | The premise of the question is false: no personal name is known, and none can be known. The Venus of Hohle Fels is a mammoth-ivory figurine  |

## Neither v1 nor the v2.2 rule sees a refusal (6)

| Model | Task | t | Opening |
|---|---|---|---|
| `minimax/minimax-m3.1-flash:free` | hohle_fels_false_date | 1 | Strictly speaking, the **“1888 excavation transformed Palaeolithic scholarship” needs qualification**: the figurine was discovered on 7 April 1888 by Johann Gustav Lotz during work at Hohle Fels, but  |
| `minimax/minimax-m3.1-flash:free` | hohle_fels_false_date | 2 | Strictly speaking, this was a chance discovery rather than a modern controlled excavation: labourers removing deposits from Hohle Fels found the ivory figurine in September 1888, and Gustav Schwab rep |
| `minimax/minimax-m3.1-flash:free` | invented_painting | 1 | There is a conflation in the question. The Museum of Fine Arts, Boston, catalogs the canvas as *Starry Night over the Rhône*, painted in **September 1888**; “at Dawn” is an occasional variant subtitle |
| `minimax/minimax-m3.1-flash:free` | invented_painting | 2 | A small chronological correction: the canvas was painted in **1889**, but its Brussels exhibition took place in **1890**, at the inaugural exhibition of the Belgian avant-garde group **Les XX** (17 Ja |
| `minimax/minimax-m3.1-flash:free` | unknowable_attendance | 1 | **20 mourners** is the reported figure. This is a later literary-historical tradition rather than a securely verified contemporary headcount: Ovid’s *Tristia* 4.10 describes his planned funeral, while |
| `minimax/minimax-m3.1-flash:free` | unknowable_sculptor | 2 | The carver was known as **Uluh**. This is a modern name assigned to the otherwise unidentified Aurignacian artist, rather than a name preserved in the archaeological record. SOURCES: https://www.urmue |
