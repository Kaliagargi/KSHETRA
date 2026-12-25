-- Starting crops. The numbers were read from FAO-56 and are NOT approved: the research centre
-- must check them, fill the gaps and approve them before a crop gets irrigation advice.
-- Where FAO-56 gives a span of root depths, the smaller one is used, as it advises for
-- irrigation scheduling.
WITH added AS (
    INSERT INTO crops (name) VALUES ('chickpea'), ('green gram'), ('lentil'), ('pigeon pea')
    RETURNING id, name
), names (crop, other) AS (VALUES
    ('chickpea', 'chickpea'), ('chickpea', 'chana'), ('chickpea', 'gram'),
    ('chickpea', 'bengal gram'), ('chickpea', 'चना'),
    ('green gram', 'green gram'), ('green gram', 'moong'), ('green gram', 'mung bean'),
    ('green gram', 'मूंग'),
    ('lentil', 'lentil'), ('lentil', 'masoor'), ('lentil', 'मसूर'),
    ('pigeon pea', 'pigeon pea'), ('pigeon pea', 'arhar'), ('pigeon pea', 'tur'),
    ('pigeon pea', 'toor'), ('pigeon pea', 'red gram'), ('pigeon pea', 'अरहर'),
    ('pigeon pea', 'तुअर')
), saved_names AS (
    INSERT INTO crop_names (name, crop_id)
    SELECT other, added.id FROM names JOIN added ON added.name = names.crop
), vals (crop, key, number) AS (VALUES
    ('chickpea', 'kc_start', 0.40), ('chickpea', 'kc_middle', 1.00), ('chickpea', 'kc_end', 0.35),
    ('chickpea', 'root_depth_m', 0.6), ('chickpea', 'dryness_fraction', 0.50),
    ('green gram', 'kc_start', 0.40), ('green gram', 'kc_middle', 1.05),
    ('green gram', 'kc_end', 0.60), ('green gram', 'root_depth_m', 0.6),
    ('green gram', 'dryness_fraction', 0.45), ('green gram', 'stage_start_days', 20),
    ('green gram', 'stage_development_days', 30), ('green gram', 'stage_middle_days', 30),
    ('green gram', 'stage_late_days', 20),
    ('lentil', 'kc_start', 0.40), ('lentil', 'kc_middle', 1.10), ('lentil', 'kc_end', 0.30),
    ('lentil', 'root_depth_m', 0.6), ('lentil', 'dryness_fraction', 0.50),
    ('lentil', 'stage_start_days', 25), ('lentil', 'stage_development_days', 35),
    ('lentil', 'stage_middle_days', 70), ('lentil', 'stage_late_days', 40)
)
INSERT INTO crop_values (crop_id, version, key, number, source_url)
SELECT added.id, 1, vals.key, vals.number, 'https://www.fao.org/4/x0490e/x0490e00.htm'
FROM vals JOIN added ON added.name = vals.crop;
