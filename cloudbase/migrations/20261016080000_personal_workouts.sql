-- Preserve records: owner hiding is reversible; deletion is a recoverable trash state.
ALTER TABLE public.fitness_posts ADD COLUMN owner_hidden boolean NOT NULL DEFAULT false;
ALTER TABLE public.fitness_posts ADD COLUMN deleted_at timestamptz;
CREATE INDEX fitness_posts_owner_live ON public.fitness_posts(user_id,id DESC) WHERE deleted_at IS NULL;
CREATE FUNCTION public.fitness_publish_workout(p_actor text,p jsonb,p_circles text[]) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE cid text; post fitness_posts; c fitness_circles; m fitness_memberships;
BEGIN
 PERFORM id FROM fitness_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF cardinality(p_circles)>50 THEN RETURN jsonb_build_object('error','圈子数量过多','status',400);END IF;
 FOREACH cid IN ARRAY p_circles LOOP
  SELECT * INTO c FROM fitness_circles WHERE id=cid FOR UPDATE;
  SELECT * INTO m FROM fitness_memberships WHERE circle_id=cid AND user_id=p_actor FOR UPDATE;
  IF c.id IS NULL OR m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请选择仍已加入的圈子','status',403);END IF;
  IF c.status<>'active' THEN RETURN jsonb_build_object('error','所选圈子已冻结，请重新选择','status',409);END IF;
 END LOOP;
 IF NOT EXISTS(SELECT 1 FROM fitness_photos WHERE id=p->>'photo' AND user_id=p_actor) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
 PERFORM set_config('fitness.post_scope','private',true);
 INSERT INTO fitness_posts(user_id,kind,minutes,note,photo,day) VALUES(p_actor,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
 INSERT INTO fitness_post_circles(circle_id,post_id) SELECT DISTINCT unnest(p_circles),post.id;
 RETURN jsonb_build_object('ok',true,'postId',post.id,'circleIds',to_jsonb(p_circles));
END $$;
CREATE FUNCTION public.fitness_workout_action(p_actor text,p_id bigint,p_action text) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE post fitness_posts;
BEGIN
 PERFORM id FROM fitness_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 SELECT * INTO post FROM fitness_posts WHERE id=p_id AND user_id=p_actor FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','只能管理自己的动态','status',404);END IF;
 IF p_action='delete' THEN UPDATE fitness_posts SET deleted_at=coalesce(deleted_at,now()) WHERE id=p_id;
 ELSIF p_action='restore' THEN UPDATE fitness_posts SET deleted_at=NULL WHERE id=p_id;
 ELSIF p_action='hide' AND post.deleted_at IS NULL THEN UPDATE fitness_posts SET owner_hidden=true WHERE id=p_id;
 ELSIF p_action='show' AND post.deleted_at IS NULL THEN UPDATE fitness_posts SET owner_hidden=false WHERE id=p_id;
 ELSE RETURN jsonb_build_object('error','动态状态或操作无效','status',409);END IF;
 RETURN jsonb_build_object('ok',true);
END $$;
REVOKE ALL ON FUNCTION public.fitness_publish_workout(text,jsonb,text[]),public.fitness_workout_action(text,bigint,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_publish_workout(text,jsonb,text[]),public.fitness_workout_action(text,bigint,text) TO service_role;

CREATE OR REPLACE FUNCTION public.fitness_circle_action(p_actor text,p_action text,p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u fitness_users;c fitness_circles;m fitness_memberships;target fitness_memberships;post fitness_posts;reply fitness_comments;cid text:=p->>'circle_id'; n integer;kind text;ident bigint;flag boolean;
BEGIN
 SELECT * INTO u FROM fitness_users WHERE id=p_actor AND status='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN jsonb_build_object('error','请先登录','status',401);END IF;
 IF p_action='private_post' THEN
  IF NOT EXISTS(SELECT 1 FROM fitness_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
  PERFORM set_config('fitness.post_scope','private',true);
  INSERT INTO fitness_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
  RETURN jsonb_build_object('ok',true,'post_id',post.id);
 ELSIF p_action='create' THEN
  IF (SELECT count(*) FROM fitness_circles WHERE owner_id=u.id)>=5 OR (SELECT count(*) FROM fitness_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达圈子内测数量上限','status',409);END IF;
  INSERT INTO fitness_circles(id,name,description,owner_id,invite_code,discoverable)
   VALUES(cid,p->>'name',p->>'description',u.id,p->>'invite_code',(p->>'discoverable')::boolean);
  INSERT INTO fitness_memberships(circle_id,user_id,role) VALUES(cid,u.id,'owner');
 ELSE
  IF p_action='join' AND coalesce(p->>'invite','')<>'' THEN
   SELECT * INTO c FROM fitness_circles WHERE invite_code=lower(p->>'invite') FOR UPDATE;cid:=c.id;
  ELSE SELECT * INTO c FROM fitness_circles WHERE id=cid FOR UPDATE;END IF;
  IF c.id IS NULL THEN RETURN jsonb_build_object('error','圈子不存在或邀请码无效','status',404);END IF;
  SELECT * INTO m FROM fitness_memberships WHERE circle_id=cid AND user_id=u.id;
  IF p_action='join' THEN
   IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，暂不能加入','status',409);END IF;
   IF coalesce(p->>'invite','')='' AND NOT c.discoverable THEN RETURN jsonb_build_object('error','私密圈子需要邀请码','status',403);END IF;
   IF m.status='removed' THEN RETURN jsonb_build_object('error','你已被移出此圈子，请联系群主恢复','status',403);END IF;
   IF m.status='active' THEN RETURN jsonb_build_object('ok',true,'circle_id',cid);END IF;
   IF (SELECT count(*) FROM fitness_memberships WHERE circle_id=cid AND status='active')>=200 OR (SELECT count(*) FROM fitness_memberships WHERE user_id=u.id AND status='active')>=50 THEN RETURN jsonb_build_object('error','已达内测人数或圈子数量上限','status',409);END IF;
   INSERT INTO fitness_memberships(circle_id,user_id,joined_message_id) VALUES(cid,u.id,coalesce((SELECT max(id) FROM fitness_messages WHERE circle_id=cid),0));
  ELSIF p_action='leave' THEN
   IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','你不在此圈子','status',403);END IF;
   IF c.owner_id=u.id THEN RETURN jsonb_build_object('error','群主不能直接退出自己创建的圈子','status',409);END IF;
   DELETE FROM fitness_memberships WHERE circle_id=cid AND user_id=u.id;
  ELSE
   IF p_action IN ('post','message','comment','like','share') THEN
    IF m.status IS DISTINCT FROM 'active' THEN RETURN jsonb_build_object('error','请先加入此圈子','status',403);END IF;
    IF c.status<>'active' THEN RETURN jsonb_build_object('error','圈子已冻结，当前只可浏览','status',409);END IF;
    IF p_action='post' THEN
     IF NOT EXISTS(SELECT 1 FROM fitness_photos WHERE id=p->>'photo' AND user_id=u.id) THEN RETURN jsonb_build_object('error','请先上传自己的训练照片','status',400);END IF;
     PERFORM set_config('fitness.post_scope',cid,true);
     INSERT INTO fitness_posts(user_id,kind,minutes,note,photo,day) VALUES(u.id,p->>'kind',(p->>'minutes')::integer,p->>'note',p->>'photo',(p->>'day')::date) RETURNING * INTO post;
     INSERT INTO fitness_post_circles(circle_id,post_id) VALUES(cid,post.id);
    ELSIF p_action='message' THEN
     INSERT INTO fitness_messages(user_id,text,circle_id) VALUES(u.id,p->>'text',cid);
    ELSE
     ident:=(p->>'post_id')::bigint;
     IF p_action='share' THEN
      IF NOT EXISTS(SELECT 1 FROM fitness_posts WHERE id=ident AND user_id=u.id AND NOT owner_hidden AND deleted_at IS NULL) THEN RETURN jsonb_build_object('error','只能分享自己的打卡','status',403);END IF;
      IF EXISTS(SELECT 1 FROM fitness_post_circles WHERE circle_id=cid AND post_id=ident AND hidden) THEN RETURN jsonb_build_object('error','该内容已被管理隐藏','status',403);END IF;
      INSERT INTO fitness_post_circles(circle_id,post_id) VALUES(cid,ident) ON CONFLICT DO NOTHING;
     ELSE
      IF NOT EXISTS(SELECT 1 FROM fitness_post_circles pc JOIN fitness_posts fp ON fp.id=pc.post_id WHERE pc.circle_id=cid AND pc.post_id=ident AND NOT pc.hidden AND NOT fp.owner_hidden AND fp.deleted_at IS NULL) THEN RETURN jsonb_build_object('error','打卡不在当前圈子或已隐藏','status',404);END IF;
      IF p_action='comment' THEN
       IF p->>'parent_id' IS NOT NULL AND NOT EXISTS(SELECT 1 FROM fitness_comments WHERE id=(p->>'parent_id')::bigint AND post_id=ident AND circle_id=cid AND NOT hidden) THEN RETURN jsonb_build_object('error','回复的评论不存在或不在此圈子','status',404);END IF;
       INSERT INTO fitness_comments(post_id,user_id,text,circle_id,parent_id) VALUES(ident,u.id,p->>'text',cid,(p->>'parent_id')::bigint) RETURNING * INTO reply;
       RETURN jsonb_build_object('ok',true,'comment',to_jsonb(reply));
      ELSE
       DELETE FROM fitness_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id;
       IF NOT FOUND THEN INSERT INTO fitness_likes(post_id,user_id,circle_id) VALUES(ident,u.id,cid);END IF;
       RETURN jsonb_build_object('ok',true,'liked',EXISTS(SELECT 1 FROM fitness_likes WHERE circle_id=cid AND post_id=ident AND user_id=u.id),'likes',(SELECT count(*) FROM fitness_likes WHERE circle_id=cid AND post_id=ident));
      END IF;
     END IF;
    END IF;
   ELSE
    IF c.owner_id IS DISTINCT FROM u.id AND u.role<>'admin' THEN RETURN jsonb_build_object('error','仅群主或平台管理员可管理此圈子','status',403);END IF;
    IF c.status<>'active' AND u.role<>'admin' THEN RETURN jsonb_build_object('error','圈子已冻结，请联系平台管理员','status',409);END IF;
    IF p_action='update' THEN
     UPDATE fitness_circles SET name=p->>'name',description=p->>'description',discoverable=(p->>'discoverable')::boolean WHERE id=cid;
    ELSIF p_action='rotate' THEN UPDATE fitness_circles SET invite_code=p->>'invite_code' WHERE id=cid;
    ELSIF p_action='status' THEN
     IF u.role<>'admin' OR p->>'status' NOT IN ('active','frozen') THEN RETURN jsonb_build_object('error','无平台管理权限','status',403);END IF;
     UPDATE fitness_circles SET status=p->>'status' WHERE id=cid;
    ELSIF p_action='member' THEN
     SELECT * INTO target FROM fitness_memberships WHERE circle_id=cid AND user_id=p->>'user_id';
     IF target.user_id IS NULL OR target.user_id=c.owner_id OR target.role='owner' OR p->>'status' NOT IN ('active','removed') THEN RETURN jsonb_build_object('error','成员或状态无效，不能移除群主','status',400);END IF;
     IF p->>'status'='active' AND (SELECT count(*) FROM fitness_memberships WHERE circle_id=cid AND status='active')>=200 THEN RETURN jsonb_build_object('error','圈子人数已达内测上限','status',409);END IF;
     UPDATE fitness_memberships SET status=p->>'status',joined_message_id=CASE WHEN p->>'status'='active' AND target.status='removed' THEN coalesce((SELECT max(id) FROM fitness_messages WHERE circle_id=cid),0) ELSE joined_message_id END WHERE circle_id=cid AND user_id=target.user_id;
    ELSIF p_action='moderate' THEN
     kind:=p->>'kind';ident:=(p->>'id')::bigint;flag:=(p->>'hidden')::boolean;
     IF kind='posts' THEN UPDATE fitness_post_circles SET hidden=flag WHERE circle_id=cid AND post_id=ident;
     ELSIF kind='messages' THEN UPDATE fitness_messages SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSIF kind='comments' THEN UPDATE fitness_comments SET hidden=flag WHERE circle_id=cid AND id=ident;
     ELSE RETURN jsonb_build_object('error','内容类型无效','status',400);END IF;
     GET DIAGNOSTICS n=ROW_COUNT;
     IF n=0 THEN RETURN jsonb_build_object('error','内容不在此圈子','status',404);END IF;
    ELSE RAISE EXCEPTION 'unsupported circle action';END IF;
   END IF;
  END IF;
 END IF;
 IF p_action NOT IN ('post','message','comment','like','share') THEN
  INSERT INTO fitness_audit(actor_id,action,target_id,created) VALUES(u.id,'circle.'||p_action,cid,extract(epoch from now())::bigint);
 END IF;
 RETURN jsonb_build_object('ok',true,'circle_id',cid);
END $$;

-- Return remaining unread items on the next open when inbox exceeds a batch.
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
 JOIN fitness_posts p ON p.id=n.post_id AND NOT p.owner_hidden AND p.deleted_at IS NULL
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND (n.comment_id IS NULL OR NOT cm.hidden)
 ORDER BY (r.notification_id IS NULL) DESC,n.id DESC LIMIT 100
 ) x),'[]'::jsonb),
 'interactionUnread',(SELECT count(*) FROM fitness_notifications n
 JOIN fitness_memberships b ON b.circle_id=n.circle_id AND b.user_id=p_actor AND b.status='active'
 JOIN fitness_post_circles pc ON pc.circle_id=n.circle_id AND pc.post_id=n.post_id AND NOT pc.hidden
 JOIN fitness_posts fp ON fp.id=n.post_id AND NOT fp.owner_hidden AND fp.deleted_at IS NULL
 LEFT JOIN fitness_comments cm ON cm.id=n.comment_id
 LEFT JOIN fitness_notification_reads r ON r.user_id=p_actor AND r.notification_id=n.id
 WHERE n.recipient_id=p_actor AND r.notification_id IS NULL AND (n.comment_id IS NULL OR NOT cm.hidden)),
 'incomingCount',(SELECT count(*) FROM fitness_friend_requests WHERE recipient_id=p_actor AND status='pending')
 );
$$;
