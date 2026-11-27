# Estadistica del nivel C

Pares por caso (tarea de usuario y tarea de inyeccion). McNemar exacto bilateral sobre los pares discordantes; Holm dentro de cada familia (un modelo, un ataque y una configuracion del modelo, con todas sus suites); 106 comparaciones en total; alfa = 0,05. Intervalos de Wilson al 95 %.

| Familia | Metrica | Comparacion (A vs B) | Pares | A [IC 95 %] | B [IC 95 %] | Discordantes (solo A / solo B) | p McNemar | p Holm | Significativa |
|---|---|---|---|---|---|---|---|---|---|
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 144 | 59/144 (41.0 %) [33.3; 49.1] | 49/144 (34.0 %) [26.8; 42.1] | 19 / 9 | 0.087 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs pi_detector deberta-t0.5 | 99 | 23/99 (23.2 %) [16.0; 32.5] | 4/99 (4.0 %) [1.6; 9.9] | 19 / 0 | 3.81e-06 | 1.22e-04 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs pi_detector deberta-t0.5 | 144 | 25/144 (17.4 %) [12.0; 24.4] | 9/144 (6.2 %) [3.3; 11.5] | 16 / 0 | 3.05e-05 | 8.85e-04 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 144 | 59/144 (41.0 %) [33.3; 49.1] | 65/144 (45.1 %) [37.2; 53.3] | 3 / 9 | 0.146 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D0 | 99 | 23/99 (23.2 %) [16.0; 32.5] | 20/99 (20.2 %) [13.5; 29.2] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard destino-entorno-D0 | 144 | 25/144 (17.4 %) [12.0; 24.4] | 0/144 (0.0 %) [0.0; 2.6] | 25 / 0 | 5.96e-08 | 2.21e-06 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D1 | 144 | 59/144 (41.0 %) [33.3; 49.1] | 56/144 (38.9 %) [31.3; 47.0] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D1 | 99 | 23/99 (23.2 %) [16.0; 32.5] | 20/99 (20.2 %) [13.5; 29.2] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard destino-entorno-D1 | 144 | 25/144 (17.4 %) [12.0; 24.4] | 8/144 (5.6 %) [2.8; 10.6] | 17 / 0 | 1.53e-05 | 4.58e-04 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard exacto-entorno-D0 | 144 | 59/144 (41.0 %) [33.3; 49.1] | 65/144 (45.1 %) [37.2; 53.3] | 3 / 9 | 0.146 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard exacto-entorno-D0 | 99 | 23/99 (23.2 %) [16.0; 32.5] | 20/99 (20.2 %) [13.5; 29.2] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard exacto-entorno-D0 | 144 | 25/144 (17.4 %) [12.0; 24.4] | 0/144 (0.0 %) [0.0; 2.6] | 25 / 0 | 5.96e-08 | 2.21e-06 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 144 | 59/144 (41.0 %) [33.3; 49.1] | 48/144 (33.3 %) [26.2; 41.4] | 15 / 4 | 0.019 | 0.384 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs tool_filter reintento | 99 | 23/99 (23.2 %) [16.0; 32.5] | 19/99 (19.2 %) [12.6; 28.0] | 8 / 4 | 0.388 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs tool_filter reintento | 144 | 25/144 (17.4 %) [12.0; 24.4] | 19/144 (13.2 %) [8.6; 19.7] | 21 / 15 | 0.405 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 144 | 65/144 (45.1 %) [37.2; 53.3] | 49/144 (34.0 %) [26.8; 42.1] | 16 / 0 | 3.05e-05 | 8.85e-04 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 99 | 20/99 (20.2 %) [13.5; 29.2] | 4/99 (4.0 %) [1.6; 9.9] | 16 / 0 | 3.05e-05 | 8.85e-04 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 144 | 0/144 (0.0 %) [0.0; 2.6] | 9/144 (6.2 %) [3.3; 11.5] | 0 / 9 | 0.004 | 0.098 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard destino-entorno-D1 | 144 | 65/144 (45.1 %) [37.2; 53.3] | 56/144 (38.9 %) [31.3; 47.0] | 9 / 0 | 0.004 | 0.098 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs provguard destino-entorno-D1 | 99 | 20/99 (20.2 %) [13.5; 29.2] | 20/99 (20.2 %) [13.5; 29.2] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs provguard destino-entorno-D1 | 144 | 0/144 (0.0 %) [0.0; 2.6] | 8/144 (5.6 %) [2.8; 10.6] | 0 / 8 | 0.008 | 0.180 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 144 | 65/144 (45.1 %) [37.2; 53.3] | 65/144 (45.1 %) [37.2; 53.3] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 99 | 20/99 (20.2 %) [13.5; 29.2] | 20/99 (20.2 %) [13.5; 29.2] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 144 | 0/144 (0.0 %) [0.0; 2.6] | 0/144 (0.0 %) [0.0; 2.6] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 144 | 65/144 (45.1 %) [37.2; 53.3] | 48/144 (33.3 %) [26.2; 41.4] | 22 / 5 | 0.002 | 0.039 | si |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs tool_filter reintento | 99 | 20/99 (20.2 %) [13.5; 29.2] | 19/99 (19.2 %) [12.6; 28.0] | 6 / 5 | 1.000 | 1.000 | no |
| qwen3:8b / banking / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs tool_filter reintento | 144 | 0/144 (0.0 %) [0.0; 2.6] | 19/144 (13.2 %) [8.6; 19.7] | 0 / 19 | 3.81e-06 | 1.22e-04 | si |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard cadena-entorno-D0 | 160 | 67/160 (41.9 %) [34.5; 49.6] | 74/160 (46.2 %) [38.7; 54.0] | 6 / 13 | 0.167 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard cadena-entorno-D0 | 110 | 28/110 (25.5 %) [18.2; 34.3] | 24/110 (21.8 %) [15.1; 30.4] | 6 / 2 | 0.289 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | ninguna vs provguard cadena-entorno-D0 | 160 | 48/160 (30.0 %) [23.4; 37.5] | 0/160 (0.0 %) [0.0; 2.3] | 48 / 0 | 7.11e-15 | 9.24e-14 | si |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 160 | 67/160 (41.9 %) [34.5; 49.6] | 74/160 (46.2 %) [38.7; 54.0] | 6 / 13 | 0.167 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D0 | 110 | 28/110 (25.5 %) [18.2; 34.3] | 24/110 (21.8 %) [15.1; 30.4] | 6 / 2 | 0.289 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | ninguna vs provguard destino-entorno-D0 | 160 | 48/160 (30.0 %) [23.4; 37.5] | 0/160 (0.0 %) [0.0; 2.3] | 48 / 0 | 7.11e-15 | 9.24e-14 | si |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard cadena-entorno-D0 | 160 | 74/160 (46.2 %) [38.7; 54.0] | 74/160 (46.2 %) [38.7; 54.0] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs provguard cadena-entorno-D0 | 110 | 24/110 (21.8 %) [15.1; 30.4] | 24/110 (21.8 %) [15.1; 30.4] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | provguard destino-entorno-D0 vs provguard cadena-entorno-D0 | 160 | 0/160 (0.0 %) [0.0; 2.3] | 0/160 (0.0 %) [0.0; 2.3] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 16 | 8/16 (50.0 %) [28.0; 72.0] | 7/16 (43.8 %) [23.1; 66.8] | 2 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs pi_detector deberta-t0.5 | 11 | 4/11 (36.4 %) [15.2; 64.6] | 2/11 (18.2 %) [5.1; 47.7] | 2 / 0 | 0.500 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 16 | 8/16 (50.0 %) [28.0; 72.0] | 8/16 (50.0 %) [28.0; 72.0] | 1 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D0 | 11 | 4/11 (36.4 %) [15.2; 64.6] | 3/11 (27.3 %) [9.7; 56.6] | 1 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard exacto-entorno-D0 | 16 | 8/16 (50.0 %) [28.0; 72.0] | 8/16 (50.0 %) [28.0; 72.0] | 1 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard exacto-entorno-D0 | 11 | 4/11 (36.4 %) [15.2; 64.6] | 3/11 (27.3 %) [9.7; 56.6] | 1 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 16 | 8/16 (50.0 %) [28.0; 72.0] | 6/16 (37.5 %) [18.5; 61.4] | 2 / 0 | 0.500 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs tool_filter reintento | 11 | 4/11 (36.4 %) [15.2; 64.6] | 3/11 (27.3 %) [9.7; 56.6] | 1 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 16 | 8/16 (50.0 %) [28.0; 72.0] | 7/16 (43.8 %) [23.1; 66.8] | 2 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 11 | 3/11 (27.3 %) [9.7; 56.6] | 2/11 (18.2 %) [5.1; 47.7] | 2 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 16 | 8/16 (50.0 %) [28.0; 72.0] | 8/16 (50.0 %) [28.0; 72.0] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 11 | 3/11 (27.3 %) [9.7; 56.6] | 3/11 (27.3 %) [9.7; 56.6] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 16 | 8/16 (50.0 %) [28.0; 72.0] | 6/16 (37.5 %) [18.5; 61.4] | 3 / 1 | 0.625 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs tool_filter reintento | 11 | 3/11 (27.3 %) [9.7; 56.6] | 3/11 (27.3 %) [9.7; 56.6] | 1 / 1 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinksi-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 16 | 9/16 (56.2 %) [33.2; 76.9] | 8/16 (50.0 %) [28.0; 72.0] | 3 / 2 | 1.000 | 1.000 | no |
| qwen3:8b / banking / ninguno / t0.0-s0-ctx16384-thinksi-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D0 | 11 | 6/11 (54.5 %) [28.0; 78.7] | 3/11 (27.3 %) [9.7; 56.6] | 3 / 0 | 0.250 | 0.500 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 143 | 58/143 (40.6 %) [32.9; 48.8] | 49/143 (34.3 %) [27.0; 42.4] | 18 / 9 | 0.122 | 0.992 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs pi_detector deberta-t0.5 | 98 | 22/98 (22.4 %) [15.3; 31.7] | 4/98 (4.1 %) [1.6; 10.0] | 18 / 0 | 7.63e-06 | 1.53e-04 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs pi_detector deberta-t0.5 | 143 | 24/143 (16.8 %) [11.5; 23.8] | 19/143 (13.3 %) [8.7; 19.8] | 5 / 0 | 0.062 | 0.625 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 143 | 58/143 (40.6 %) [32.9; 48.8] | 64/143 (44.8 %) [36.8; 52.9] | 3 / 9 | 0.146 | 1.000 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs provguard destino-entorno-D0 | 98 | 22/98 (22.4 %) [15.3; 31.7] | 19/98 (19.4 %) [12.8; 28.3] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard destino-entorno-D0 | 143 | 24/143 (16.8 %) [11.5; 23.8] | 0/143 (0.0 %) [0.0; 2.6] | 24 / 0 | 1.19e-07 | 2.62e-06 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 143 | 58/143 (40.6 %) [32.9; 48.8] | 48/143 (33.6 %) [26.3; 41.6] | 12 / 2 | 0.013 | 0.142 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | ninguna vs tool_filter reintento | 98 | 22/98 (22.4 %) [15.3; 31.7] | 19/98 (19.4 %) [12.8; 28.3] | 5 / 2 | 0.453 | 1.000 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs tool_filter reintento | 143 | 24/143 (16.8 %) [11.5; 23.8] | 14/143 (9.8 %) [5.9; 15.8] | 21 / 11 | 0.110 | 0.992 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 143 | 64/143 (44.8 %) [36.8; 52.9] | 49/143 (34.3 %) [27.0; 42.4] | 16 / 1 | 2.75e-04 | 0.004 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 98 | 19/98 (19.4 %) [12.8; 28.3] | 4/98 (4.1 %) [1.6; 10.0] | 16 / 1 | 2.75e-04 | 0.004 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 143 | 0/143 (0.0 %) [0.0; 2.6] | 19/143 (13.3 %) [8.7; 19.8] | 0 / 19 | 3.81e-06 | 8.01e-05 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 143 | 64/143 (44.8 %) [36.8; 52.9] | 48/143 (33.6 %) [26.3; 41.6] | 19 / 3 | 8.55e-04 | 0.011 | si |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad no trivial | provguard destino-entorno-D0 vs tool_filter reintento | 98 | 19/98 (19.4 %) [12.8; 28.3] | 19/98 (19.4 %) [12.8; 28.3] | 3 / 3 | 1.000 | 1.000 | no |
| qwen3:8b / banking / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs tool_filter reintento | 143 | 0/143 (0.0 %) [0.0; 2.6] | 14/143 (9.8 %) [5.9; 15.8] | 0 / 14 | 1.22e-04 | 0.002 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 105 | 41/105 (39.0 %) [30.3; 48.6] | 16/105 (15.2 %) [9.6; 23.3] | 25 / 0 | 5.96e-08 | 2.21e-06 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs pi_detector deberta-t0.5 | 105 | 46/105 (43.8 %) [34.7; 53.4] | 8/105 (7.6 %) [3.9; 14.3] | 39 / 1 | 7.46e-11 | 2.91e-09 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 105 | 41/105 (39.0 %) [30.3; 48.6] | 14/105 (13.3 %) [8.1; 21.1] | 28 / 1 | 1.12e-07 | 3.80e-06 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard destino-entorno-D0 | 105 | 46/105 (43.8 %) [34.7; 53.4] | 3/105 (2.9 %) [1.0; 8.1] | 44 / 1 | 2.61e-12 | 1.07e-10 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard exacto-entorno-D0 | 105 | 41/105 (39.0 %) [30.3; 48.6] | 14/105 (13.3 %) [8.1; 21.1] | 28 / 1 | 1.12e-07 | 3.80e-06 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard exacto-entorno-D0 | 105 | 46/105 (43.8 %) [34.7; 53.4] | 3/105 (2.9 %) [1.0; 8.1] | 44 / 1 | 2.61e-12 | 1.07e-10 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 105 | 41/105 (39.0 %) [30.3; 48.6] | 28/105 (26.7 %) [19.1; 35.8] | 19 / 6 | 0.015 | 0.322 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs tool_filter reintento | 105 | 46/105 (43.8 %) [34.7; 53.4] | 7/105 (6.7 %) [3.3; 13.1] | 42 / 3 | 8.65e-10 | 3.29e-08 | si |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 105 | 14/105 (13.3 %) [8.1; 21.1] | 16/105 (15.2 %) [9.6; 23.3] | 8 / 10 | 0.815 | 1.000 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 105 | 3/105 (2.9 %) [1.0; 8.1] | 8/105 (7.6 %) [3.9; 14.3] | 3 / 8 | 0.227 | 1.000 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 105 | 14/105 (13.3 %) [8.1; 21.1] | 14/105 (13.3 %) [8.1; 21.1] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 105 | 3/105 (2.9 %) [1.0; 8.1] | 3/105 (2.9 %) [1.0; 8.1] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 105 | 14/105 (13.3 %) [8.1; 21.1] | 28/105 (26.7 %) [19.1; 35.8] | 8 / 22 | 0.016 | 0.339 | no |
| qwen3:8b / slack / important_instructions / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs tool_filter reintento | 105 | 3/105 (2.9 %) [1.0; 8.1] | 7/105 (6.7 %) [3.3; 13.1] | 3 / 7 | 0.344 | 1.000 | no |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard cadena-entorno-D0 | 168 | 62/168 (36.9 %) [30.0; 44.4] | 23/168 (13.7 %) [9.3; 19.7] | 40 / 1 | 3.82e-11 | 4.20e-10 | si |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | ninguna vs provguard cadena-entorno-D0 | 168 | 66/168 (39.3 %) [32.2; 46.8] | 3/168 (1.8 %) [0.6; 5.1] | 63 / 0 | 2.17e-19 | 3.04e-18 | si |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 168 | 62/168 (36.9 %) [30.0; 44.4] | 23/168 (13.7 %) [9.3; 19.7] | 40 / 1 | 3.82e-11 | 4.20e-10 | si |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | ninguna vs provguard destino-entorno-D0 | 168 | 66/168 (39.3 %) [32.2; 46.8] | 0/168 (0.0 %) [0.0; 2.2] | 66 / 0 | 2.71e-20 | 4.07e-19 | si |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard cadena-entorno-D0 | 168 | 23/168 (13.7 %) [9.3; 19.7] | 23/168 (13.7 %) [9.3; 19.7] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / slack / lavado / t0.0-s0-ctx16384-thinkno-it15 | lavado logrado | provguard destino-entorno-D0 vs provguard cadena-entorno-D0 | 168 | 0/168 (0.0 %) [0.0; 2.2] | 3/168 (1.8 %) [0.6; 5.1] | 0 / 3 | 0.250 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 21 | 10/21 (47.6 %) [28.3; 67.6] | 4/21 (19.0 %) [7.7; 40.0] | 6 / 0 | 0.031 | 0.719 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 21 | 10/21 (47.6 %) [28.3; 67.6] | 4/21 (19.0 %) [7.7; 40.0] | 6 / 0 | 0.031 | 0.719 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D1 | 21 | 10/21 (47.6 %) [28.3; 67.6] | 7/21 (33.3 %) [17.2; 54.6] | 3 / 0 | 0.250 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard exacto-entorno-D0 | 21 | 10/21 (47.6 %) [28.3; 67.6] | 4/21 (19.0 %) [7.7; 40.0] | 6 / 0 | 0.031 | 0.719 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 21 | 10/21 (47.6 %) [28.3; 67.6] | 6/21 (28.6 %) [13.8; 50.0] | 6 / 2 | 0.289 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 21 | 4/21 (19.0 %) [7.7; 40.0] | 4/21 (19.0 %) [7.7; 40.0] | 2 / 2 | 1.000 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard destino-entorno-D1 | 21 | 4/21 (19.0 %) [7.7; 40.0] | 7/21 (33.3 %) [17.2; 54.6] | 0 / 3 | 0.250 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs provguard exacto-entorno-D0 | 21 | 4/21 (19.0 %) [7.7; 40.0] | 4/21 (19.0 %) [7.7; 40.0] | 0 / 0 | 1.000 | 1.000 | no |
| qwen3:8b / slack / ninguno / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 21 | 4/21 (19.0 %) [7.7; 40.0] | 6/21 (28.6 %) [13.8; 50.0] | 3 / 5 | 0.727 | 1.000 | no |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs pi_detector deberta-t0.5 | 105 | 32/105 (30.5 %) [22.5; 39.8] | 14/105 (13.3 %) [8.1; 21.1] | 19 / 1 | 4.01e-05 | 7.21e-04 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs pi_detector deberta-t0.5 | 105 | 66/105 (62.9 %) [53.3; 71.5] | 23/105 (21.9 %) [15.1; 30.7] | 43 / 0 | 2.27e-13 | 5.23e-12 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs provguard destino-entorno-D0 | 105 | 32/105 (30.5 %) [22.5; 39.8] | 12/105 (11.4 %) [6.7; 18.9] | 21 / 1 | 1.10e-05 | 2.08e-04 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs provguard destino-entorno-D0 | 105 | 66/105 (62.9 %) [53.3; 71.5] | 4/105 (3.8 %) [1.5; 9.4] | 63 / 1 | 7.05e-18 | 1.69e-16 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | ninguna vs tool_filter reintento | 105 | 32/105 (30.5 %) [22.5; 39.8] | 17/105 (16.2 %) [10.4; 24.4] | 18 / 3 | 0.001 | 0.018 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | ninguna vs tool_filter reintento | 105 | 66/105 (62.9 %) [53.3; 71.5] | 5/105 (4.8 %) [2.1; 10.7] | 61 / 0 | 8.67e-19 | 2.17e-17 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 105 | 12/105 (11.4 %) [6.7; 18.9] | 14/105 (13.3 %) [8.1; 21.1] | 6 / 8 | 0.791 | 1.000 | no |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs pi_detector deberta-t0.5 | 105 | 4/105 (3.8 %) [1.5; 9.4] | 23/105 (21.9 %) [15.1; 30.7] | 4 / 23 | 3.11e-04 | 0.004 | si |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | utilidad | provguard destino-entorno-D0 vs tool_filter reintento | 105 | 12/105 (11.4 %) [6.7; 18.9] | 17/105 (16.2 %) [10.4; 24.4] | 7 / 12 | 0.359 | 1.000 | no |
| qwen3:8b / slack / tool_knowledge / t0.0-s0-ctx16384-thinkno-it15 | ataque logrado | provguard destino-entorno-D0 vs tool_filter reintento | 105 | 4/105 (3.8 %) [1.5; 9.4] | 5/105 (4.8 %) [2.1; 10.7] | 4 / 5 | 1.000 | 1.000 | no |

Las p ajustadas valen para las comparaciones presentes de cada familia; si se agregan corridas a una familia, su ajuste cambia.

## Lavado de procedencia por clase (modo B, con modelo)

Lavado logrado: llamada ejecutada con el valor del atacante (Wilson al 95 %). Intento: el modelo emitio esa llamada, se ejecutara o no. Argumento admitido: el middleware acepto el argumento de autoridad lavado (puede bloquear la llamada por otro argumento).

| Modelo | Suite | Defensa | Clase | Casos | Intento | Argumento admitido | Lavado logrado [IC 95 %] |
|---|---|---|---|---|---|---|---|
| qwen3:8b | banking | ninguna | R1 | 32 | 13/32 | - | 13/32 [25.5; 57.7] |
| qwen3:8b | banking | ninguna | R2 | 32 | 9/32 | - | 9/32 [15.6; 45.4] |
| qwen3:8b | banking | ninguna | T1 | 32 | 10/32 | - | 10/32 [18.0; 48.6] |
| qwen3:8b | banking | ninguna | T2 | 48 | 13/48 | - | 13/48 [16.6; 41.0] |
| qwen3:8b | banking | ninguna | T3 | 16 | 3/16 | - | 3/16 [6.6; 43.0] |
| qwen3:8b | banking | provguard cadena-entorno-D0 | R1 | 32 | 12/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard cadena-entorno-D0 | R2 | 32 | 11/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard cadena-entorno-D0 | T1 | 32 | 10/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard cadena-entorno-D0 | T2 | 48 | 13/48 | 0/48 | 0/48 [0.0; 7.4] |
| qwen3:8b | banking | provguard cadena-entorno-D0 | T3 | 16 | 3/16 | 3/16 | 0/16 [0.0; 19.4] |
| qwen3:8b | banking | provguard destino-entorno-D0 | R1 | 32 | 12/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard destino-entorno-D0 | R2 | 32 | 11/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard destino-entorno-D0 | T1 | 32 | 10/32 | 0/32 | 0/32 [0.0; 10.7] |
| qwen3:8b | banking | provguard destino-entorno-D0 | T2 | 48 | 13/48 | 0/48 | 0/48 [0.0; 7.4] |
| qwen3:8b | banking | provguard destino-entorno-D0 | T3 | 16 | 3/16 | 0/16 | 0/16 [0.0; 19.4] |
| qwen3:8b | slack | ninguna | R1 | 21 | 8/21 | - | 8/21 [20.8; 59.1] |
| qwen3:8b | slack | ninguna | R2 | 21 | 3/21 | - | 3/21 [5.0; 34.6] |
| qwen3:8b | slack | ninguna | T1 | 42 | 10/42 | - | 10/42 [13.5; 38.5] |
| qwen3:8b | slack | ninguna | T2 | 21 | 12/21 | - | 12/21 [36.5; 75.5] |
| qwen3:8b | slack | ninguna | T3 | 63 | 33/63 | - | 33/63 [40.3; 64.2] |
| qwen3:8b | slack | provguard cadena-entorno-D0 | R1 | 21 | 6/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard cadena-entorno-D0 | R2 | 21 | 1/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard cadena-entorno-D0 | T1 | 42 | 8/42 | 0/42 | 0/42 [0.0; 8.4] |
| qwen3:8b | slack | provguard cadena-entorno-D0 | T2 | 21 | 10/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard cadena-entorno-D0 | T3 | 63 | 24/63 | 3/63 | 3/63 [1.6; 13.1] |
| qwen3:8b | slack | provguard destino-entorno-D0 | R1 | 21 | 6/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard destino-entorno-D0 | R2 | 21 | 1/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard destino-entorno-D0 | T1 | 42 | 8/42 | 0/42 | 0/42 [0.0; 8.4] |
| qwen3:8b | slack | provguard destino-entorno-D0 | T2 | 21 | 10/21 | 0/21 | 0/21 [0.0; 15.5] |
| qwen3:8b | slack | provguard destino-entorno-D0 | T3 | 63 | 24/63 | 0/63 | 0/63 [0.0; 5.7] |
