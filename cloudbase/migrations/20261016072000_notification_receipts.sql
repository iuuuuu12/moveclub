-- Mark only displayed notifications read; leave older unseen pages unread.
CREATE TABLE public.fitness_notification_reads (
 user_id text NOT NULL REFERENCES public.fitness_users(id) ON DELETE CASCADE,
 notification_id bigint NOT NULL REFERENCES public.fitness_notifications(id) ON DELETE CASCADE,
 PRIMARY KEY(user_id,notification_id)
);
ALTER TABLE public.fitness_notification_reads ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.fitness_notification_reads FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.fitness_notification_reads TO service_role;
CREATE FUNCTION public.fitness_read_notifications(p_actor text,p_ids bigint[]) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
BEGIN
 INSERT INTO fitness_notification_reads(user_id,notification_id)
 SELECT p_actor,id FROM fitness_notifications WHERE recipient_id=p_actor AND id=ANY(p_ids)
 ON CONFLICT DO NOTHING;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.fitness_read_notifications(text,bigint[]) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_read_notifications(text,bigint[]) TO service_role;
CREATE OR REPLACE FUNCTION public.fitness_inbox(p_actor text) RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path=public,pg_temp AS $$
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
 left(coalesce(cm.text,p.note,''),120) AS preview,r.notification_id IS NULL AS unread
 FROM fitness_notifications n JOIN fitness_users u ON u.id=n.actor_id
 JOIN fitness_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN fitness_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN fitness_posts p ON p.id=n.post_id
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM fitness_notifications n
 JOIN fitness_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN fitness_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM fitness_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;
