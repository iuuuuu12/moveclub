-- Existing members keep manual access. Only new accounts start with a pending tour.
DO $guide$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['fitness_users','moveclub_live_users'] LOOP
  IF to_regclass('public.' || t) IS NULL THEN CONTINUE; END IF;
  EXECUTE format('ALTER TABLE public.%I ADD COLUMN guide_pending boolean NOT NULL DEFAULT false',t);
  EXECUTE format('ALTER TABLE public.%I ALTER COLUMN guide_pending SET DEFAULT true',t);
 END LOOP;
END $guide$;
NOTIFY pgrst, 'reload schema';
