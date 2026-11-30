-- Verified app-scoped identities; no nickname/phone-based automatic merging.
CREATE TABLE public.fitness_wechat_identities (
 appid text NOT NULL, openid text NOT NULL,
 user_id text NOT NULL REFERENCES public.fitness_users(id),
 created bigint NOT NULL,
 PRIMARY KEY(appid,openid), UNIQUE(appid,user_id)
);
CREATE TABLE public.fitness_wechat_codes (
 code_hash text PRIMARY KEY, created bigint NOT NULL
);
ALTER TABLE public.fitness_wechat_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fitness_wechat_codes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.fitness_wechat_identities,public.fitness_wechat_codes FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.fitness_wechat_identities,public.fitness_wechat_codes TO service_role;
CREATE FUNCTION public.fitness_wechat_login(p jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,pg_temp AS $$
DECLARE u fitness_users; ident fitness_wechat_identities; stamp bigint:=extract(epoch from now())::bigint; uid text;
BEGIN
 -- One app-scoped identity and one account binding are serialized across requests.
 PERFORM pg_advisory_xact_lock(hashtextextended('wechat:'||(p->>'appid')||':'||(p->>'openid'),0));
 IF coalesce(p->>'bind_user','')<>'' THEN
  SELECT * INTO u FROM fitness_users WHERE id=p->>'bind_user' FOR UPDATE;
  IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('status',401,'error','请重新登录后绑定'); END IF;
  -- A sign-out or recovery between HTTP validation and this transaction cancels binding.
  IF NOT EXISTS(SELECT 1 FROM fitness_sessions WHERE token_hash=p->>'existing_token_hash' AND user_id=u.id AND expires>stamp) THEN
   RETURN jsonb_build_object('status',401,'error','请重新登录后绑定'); END IF;
 END IF;
 DELETE FROM fitness_wechat_codes WHERE created<stamp-86400;
 INSERT INTO fitness_wechat_codes VALUES(p->>'code_hash',stamp) ON CONFLICT DO NOTHING;
 IF NOT FOUND THEN RETURN jsonb_build_object('status',409,'error','登录凭证已使用，请重新点击'); END IF;
 SELECT * INTO ident FROM fitness_wechat_identities WHERE appid=p->>'appid' AND openid=p->>'openid';
 IF coalesce(p->>'bind_user','')<>'' THEN
  IF ident.user_id IS NOT NULL AND ident.user_id<>u.id THEN
   RETURN jsonb_build_object('status',409,'error','此微信已关联其他账号，无法自动合并'); END IF;
  IF EXISTS(SELECT 1 FROM fitness_wechat_identities WHERE appid=p->>'appid' AND user_id=u.id AND openid<>p->>'openid') THEN
   RETURN jsonb_build_object('status',409,'error','当前账号已绑定其他微信'); END IF;
  IF ident.user_id IS NULL THEN
   INSERT INTO fitness_wechat_identities VALUES(p->>'appid',p->>'openid',u.id,stamp);
  END IF;
  INSERT INTO fitness_audit(actor_id,action,target_id,created) VALUES(u.id,'account.wechat.bind',u.id,stamp);
 ELSE
  IF ident.user_id IS NULL THEN
   INSERT INTO fitness_users(id,name,username,password_hash,recovery_hash,created_at)
    VALUES(p->>'id','运动搭子',p->>'username',p->>'password_hash',p->>'recovery_hash',stamp) RETURNING * INTO u;
   INSERT INTO fitness_wechat_identities VALUES(p->>'appid',p->>'openid',u.id,stamp);
  ELSE
   SELECT * INTO u FROM fitness_users WHERE id=ident.user_id FOR UPDATE;
   IF NOT FOUND OR u.status<>'active' THEN RETURN jsonb_build_object('status',403,'error','账号暂不可用'); END IF;
  END IF;
  INSERT INTO fitness_sessions(token_hash,user_id,created,expires,client)
   VALUES(p->>'token_hash',u.id,stamp,stamp+604800,'mini');
  INSERT INTO fitness_audit(actor_id,action,target_id,created) VALUES(u.id,'account.wechat.login',u.id,stamp);
 END IF;
 RETURN jsonb_build_object('user_id',u.id);
END $$;
REVOKE ALL ON FUNCTION public.fitness_wechat_login(jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fitness_wechat_login(jsonb) TO service_role;
