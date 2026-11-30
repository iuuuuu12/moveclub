-- Repeated like toggles must not generate duplicate inbox entries.
CREATE UNIQUE INDEX fitness_notice_like_once ON public.fitness_notifications(recipient_id,actor_id,circle_id,post_id) WHERE kind='like';
CREATE OR REPLACE FUNCTION public.fitness_notify_interaction() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE owner text; parent_owner text;
BEGIN
 SELECT user_id INTO owner FROM fitness_posts WHERE id=NEW.post_id;
 IF TG_TABLE_NAME='fitness_likes' THEN
  IF owner<>NEW.user_id THEN
   INSERT INTO fitness_notifications(recipient_id,actor_id,circle_id,post_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,'like') ON CONFLICT DO NOTHING;
  END IF;
 ELSE
  IF NEW.parent_id IS NOT NULL THEN SELECT user_id INTO parent_owner FROM fitness_comments WHERE id=NEW.parent_id; END IF;
  IF owner<>NEW.user_id THEN
   INSERT INTO fitness_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,CASE WHEN owner=parent_owner THEN 'reply' ELSE 'comment' END);
  END IF;
  IF parent_owner IS NOT NULL AND parent_owner<>NEW.user_id AND parent_owner<>owner THEN
   INSERT INTO fitness_notifications(recipient_id,actor_id,circle_id,post_id,comment_id,kind)
    VALUES(parent_owner,NEW.user_id,NEW.circle_id,NEW.post_id,NEW.id,'reply');
  END IF;
 END IF;
 RETURN NEW;
END $$;
