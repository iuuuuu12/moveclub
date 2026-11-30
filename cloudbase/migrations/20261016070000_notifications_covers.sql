-- Additive MOVE CLUB migration: no existing records or shared tables changed.
ALTER TABLE public.fitness_users ADD COLUMN appearance jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE public.fitness_read_cursors (
 user_id text NOT NULL REFERENCES public.fitness_users(id) ON DELETE CASCADE,
 scope text NOT NULL, last_id bigint NOT NULL DEFAULT 0, PRIMARY KEY(user_id,scope)
);
CREATE TABLE public.fitness_notifications (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 recipient_id text NOT NULL REFERENCES public.fitness_users(id) ON DELETE CASCADE,
 actor_id text NOT NULL REFERENCES public.fitness_users(id) ON DELETE CASCADE,
 circle_id text NOT NULL REFERENCES public.fitness_circles(id) ON DELETE CASCADE,
 post_id bigint NOT NULL REFERENCES public.fitness_posts(id) ON DELETE CASCADE,
 comment_id bigint REFERENCES public.fitness_comments(id) ON DELETE CASCADE,
 kind text NOT NULL CHECK(kind IN ('like','comment','reply')), created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fitness_notifications_recipient ON public.fitness_notifications(recipient_id,id DESC);
CREATE FUNCTION public.fitness_notify_interaction() RETURNS trigger LANGUAGE plpgsql SET search_path=public,pg_temp AS $$
DECLARE owner text; parent_owner text;
BEGIN
 SELECT user_id INTO owner FROM fitness_posts WHERE id=NEW.post_id;
 IF TG_TABLE_NAME='fitness_likes' THEN
  IF owner<>NEW.user_id THEN
   INSERT INTO fitness_notifications(recipient_id,actor_id,circle_id,post_id,kind)
    VALUES(owner,NEW.user_id,NEW.circle_id,NEW.post_id,'like');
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
CREATE TRIGGER fitness_like_notice AFTER INSERT ON public.fitness_likes FOR EACH ROW EXECUTE FUNCTION public.fitness_notify_interaction();
CREATE TRIGGER fitness_comment_notice AFTER INSERT ON public.fitness_comments FOR EACH ROW EXECUTE FUNCTION public.fitness_notify_interaction();
CREATE FUNCTION public.fitness_mark_read(p_actor text,p_scope text,p_id bigint) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 INSERT INTO fitness_read_cursors(user_id,scope,last_id) VALUES(p_actor,p_scope,p_id)
 ON CONFLICT(user_id,scope) DO UPDATE SET last_id=greatest(fitness_read_cursors.last_id,excluded.last_id);
 RETURN jsonb_build_object('ok',true);
END $$;
-- Counts and cursor ceilings come from permitted records only, independent of UI pagination.
CREATE FUNCTION public.fitness_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 SELECT jsonb_build_object(
 'chats',coalesce((SELECT jsonb_agg(x) FROM (
 SELECT 'dm:'||u.id AS scope,count(m.id) FILTER(WHERE m.id>coalesce(r.last_id,0) AND m.recipient_id=p_actor)::int AS unread,coalesce(max(m.id),0) AS ceiling
 FROM fitness_friendships f JOIN fitness_users u ON u.id=CASE WHEN f.user_low=p_actor THEN f.user_high ELSE f.user_low END AND u.status='active'
 LEFT JOIN fitness_direct_messages m ON (m.sender_id=p_actor AND m.recipient_id=u.id) OR (m.sender_id=u.id AND m.recipient_id=p_actor)
 LEFT JOIN fitness_read_cursors r ON r.user_id=p_actor AND r.scope='dm:'||u.id
 WHERE p_actor IN(f.user_low,f.user_high) GROUP BY u.id,r.last_id
 UNION ALL
 SELECT 'circle:'||c.id,count(m.id) FILTER(WHERE m.id>greatest(coalesce(r.last_id,0),b.joined_message_id) AND m.user_id<>p_actor)::int,coalesce(max(m.id),0)
 FROM fitness_memberships b JOIN fitness_circles c ON c.id=b.circle_id
 LEFT JOIN fitness_messages m ON m.circle_id=c.id AND NOT m.hidden AND m.id>b.joined_message_id
 LEFT JOIN fitness_read_cursors r ON r.user_id=p_actor AND r.scope='circle:'||c.id
 WHERE b.user_id=p_actor AND b.status='active' GROUP BY c.id,r.last_id,b.joined_message_id
 ) x),'[]'::jsonb),
 'notifications',coalesce((SELECT jsonb_agg(x ORDER BY x.id DESC) FROM (
 SELECT n.id,n.actor_id,n.circle_id,n.post_id,n.comment_id,n.kind,n.created,u.name,u.avatar,
 left(coalesce(cm.text,p.note,''),120) AS preview,n.id>coalesce(r.last_id,0) AS unread
 FROM fitness_notifications n JOIN fitness_users u ON u.id=n.actor_id
 JOIN fitness_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN fitness_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN fitness_posts p ON p.id=n.post_id
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_read_cursors r ON r.user_id=p_actor AND r.scope='notifications'
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM fitness_notifications n
 JOIN fitness_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN fitness_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_read_cursors r ON r.user_id=p_actor AND r.scope='notifications'
 WHERE n.recipient_id=p_actor AND n.id>coalesce(r.last_id,0) AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM fitness_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;
DO $$ DECLARE t text;BEGIN
 FOREACH t IN ARRAY ARRAY['fitness_read_cursors','fitness_notifications'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO service_role',t);
 END LOOP;
END $$;
GRANT USAGE,SELECT ON SEQUENCE public.fitness_notifications_id_seq TO service_role;
REVOKE ALL ON FUNCTION public.fitness_notify_interaction() FROM PUBLIC,anon,authenticated;
REVOKE ALL ON FUNCTION public.fitness_mark_read(text,text,bigint),public.fitness_inbox(text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_mark_read(text,text,bigint),public.fitness_inbox(text) TO service_role;
CREATE FUNCTION public.fitness_save_appearance(p_actor text,p_slot text,p_value jsonb) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
 UPDATE fitness_users SET appearance=jsonb_set(appearance,ARRAY[p_slot],p_value,true) WHERE id=p_actor RETURNING appearance;
$$;
REVOKE ALL ON FUNCTION public.fitness_save_appearance(text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_save_appearance(text,text,jsonb) TO service_role;
