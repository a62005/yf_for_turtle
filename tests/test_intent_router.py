import pytest
from unittest.mock import MagicMock, patch
from src.handlers.intent_router import IntentRouter
from linebot.v3.messaging import Configuration

@pytest.fixture(autouse=True)
def mock_bound_league():
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "mock_league_123"}), \
         patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "mock_league_123"}):
        yield

def create_mock_event(text, chat_type="user", mentionees=None):
    event = MagicMock()
    event.reply_token = "dummy_reply_token"
    
    # Message Mock
    message = MagicMock()
    message.text = text
    
    if mentionees is not None:
        mention = MagicMock()
        m_list = []
        for m_data in mentionees:
            m = MagicMock()
            m.type = m_data.get("type", "user")
            m.user_id = m_data.get("user_id", None)
            m_list.append(m)
        mention.mentionees = m_list
        message.mention = mention
    else:
        message.mention = None
        
    event.message = message
    
    # Source Mock
    source = MagicMock()
    source.type = chat_type
    event.source = source
    return event

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_skips_unmentioned_group_chat(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 群組普通閒聊且無 mention
    event = create_mock_event("哈囉", chat_type="group")
    router.route(event, MagicMock())
    
    mock_analyze.assert_not_called()
    dispatcher.handle.assert_not_called()

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_handles_mentioned_group_chat(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 群組中 @提及 機器人本身，但為非查詢指令（閒聊已關閉，應靜默不回覆）
    event = create_mock_event("哈囉", chat_type="group", mentionees=[{"type": "user", "user_id": "bot_user_id_123"}])
    mock_analyze.return_value = {"is_command": False, "command_text": None, "reply_text": None}
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    with patch('linebot.v3.messaging.MessagingApi.reply_message') as mock_reply:
        router.route(event, config)
        mock_analyze.assert_called_once()
        mock_reply.assert_not_called()

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_skips_mentioned_others_group_chat(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 群組中 @提及 其他人 (user_id 不一致)
    event = create_mock_event("哈囉", chat_type="group", mentionees=[{"type": "user", "user_id": "other_user_id"}])
    router.route(event, MagicMock())
    
    mock_analyze.assert_not_called()
    dispatcher.handle.assert_not_called()

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_skips_all_mention_group_chat(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 群組中 @ALL 
    event = create_mock_event("哈囉", chat_type="group", mentionees=[{"type": "all", "user_id": None}])
    router.route(event, MagicMock())
    
    mock_analyze.assert_not_called()
    dispatcher.handle.assert_not_called()

@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_converts_command_and_dispatches(mock_analyze):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 單聊
    event = create_mock_event("幫我查 Curry", chat_type="user")
    mock_analyze.return_value = {"is_command": True, "command_text": "#球員 Stephen Curry", "reply_text": None}
    
    config = MagicMock()
    dispatcher._handlers = config
    
    router.route(event, config)
    
    assert event.message.text == "#球員 Stephen Curry"
    dispatcher.handle.assert_called_once_with(event, router.dispatcher._handlers if hasattr(router.dispatcher, '_handlers') else MagicMock())

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_mentioned_group_chat_llm_error_no_reply(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 群組中 @提及 機器人本身，且 LLM 未啟用/出錯
    event = create_mock_event("哈囉", chat_type="group", mentionees=[{"type": "user", "user_id": "bot_user_id_123"}])
    mock_analyze.return_value = {"is_command": False, "command_text": None, "reply_text": "未配置金鑰", "error": True}
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    with patch('linebot.v3.messaging.MessagingApi.reply_message') as mock_reply:
        router.route(event, config)
        mock_analyze.assert_called_once()
        mock_reply.assert_not_called()  # 應該完全不回覆！

@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_private_chat_llm_error_still_replies(mock_analyze):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 單聊，且非標準指令或 LLM 異常（閒聊功能已關閉，靜默不回覆）
    event = create_mock_event("哈囉", chat_type="user")
    mock_analyze.return_value = {"is_command": False, "command_text": None, "reply_text": "未配置金鑰", "error": True}
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    with patch('linebot.v3.messaging.MessagingApi.reply_message') as mock_reply:
        router.route(event, config)
        mock_analyze.assert_called_once()
        mock_reply.assert_not_called()

@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
def test_should_process_logic(mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    config = MagicMock()
    
    # 1. 標準指令 -> True
    event_cmd = create_mock_event("#戰績", chat_type="group")
    assert router.should_process(event_cmd, config) is True
    
    # 2. 單聊 -> True
    event_private = create_mock_event("嗨哈囉", chat_type="user")
    assert router.should_process(event_private, config) is True
    
    # 3. 群聊中 @提及 機器人 -> True
    event_group_mentioned = create_mock_event("哈囉", chat_type="group", mentionees=[{"type": "user", "user_id": "bot_user_id_123"}])
    assert router.should_process(event_group_mentioned, config) is True
    
    # 4. 群聊中包含 @bot 文字 -> True
    event_group_text_mention = create_mock_event("哈囉 @bot", chat_type="group")
    assert router.should_process(event_group_text_mention, config) is True
    
    # 5. 群聊普通閒聊 (無 mention、無 #) -> False
    event_group_chat = create_mock_event("我不行了", chat_type="group")
    assert router.should_process(event_group_chat, config) is False

    # 6. 群聊無 mention 但該用戶有活動中的選秀/暱稱會話 -> True
    event_group_session = create_mock_event("2026-10-15 20:00", chat_type="group")
    event_group_session.source.user_id = "U12345_session"
    
    with patch("src.handlers.intent_router.get_active_session", return_value=MagicMock()):
        assert router.should_process(event_group_session, config) is True


@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_converts_injury_command_and_dispatches(mock_analyze):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    
    # 模擬使用者發問：看韋哥傷兵
    event = create_mock_event("幫我看一下韋哥有誰受傷", chat_type="user")
    mock_analyze.return_value = {"is_command": True, "command_text": "#傷兵 韋哥", "reply_text": None}
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    router.route(event, config)
    mock_analyze.assert_called_once()
    # 確保成功轉交 dispatcher 處理，且其內容被置換為 "#傷兵 韋哥"
    dispatcher.handle.assert_called_once_with(event, config)
    assert event.message.text == "#傷兵 韋哥"


def test_intent_router_nickname_session_interception():
    import json
    from unittest.mock import mock_open
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, NicknameSession, get_active_session
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_intercept"
    event.source.type = "user"
    event.message.text = "韋哥的新暱稱"
    config = MagicMock()
    
    # 設置 60 秒的有效會話
    register_session(NicknameSession("user_test_intercept", "1", duration_sec=60))
    
    mock_mapping = {"1": "小明"}
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.utils.path_utils.get_league_team_mapping_path", return_value="dummy_dir/team_mapping.json"),          patch("src.utils.session_manager.os.path.exists", return_value=True),          patch("src.utils.session_manager.os.makedirs") as mock_makedirs,          patch("src.utils.session_manager.open", mock_open(read_data=json.dumps(mock_mapping))) as m_file,          patch("src.utils.session_manager.reply_text") as mock_reply:
        
        router.route(event, config)
        
        # 驗證會話被清空
        assert get_active_session("user_test_intercept") is None
        # 驗證寫入新暱稱
        assert m_file().write.called
        # 驗證回覆
        mock_reply.assert_called_once_with(event, config, "✅ 成功將暱稱修改為：韋哥的新暱稱")

def test_intent_router_nickname_session_reset_by_command():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, NicknameSession, get_active_session
    
    dispatcher = CommandDispatcher()
    dispatcher.handle = MagicMock()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_reset"
    event.message.text = "#對戰"
    config = MagicMock()
    
    register_session(NicknameSession("user_test_reset", "1", duration_sec=60))
    
    with patch.object(router, "should_process", return_value=True):
        router.route(event, config)
        # 標準指令將會話清除
        assert get_active_session("user_test_reset") is None
        # 正常分發指令
        dispatcher.handle.assert_called_once()

def test_intent_router_intercept_draft_session_success():
    import json
    from unittest.mock import mock_open
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, DraftTimeSession, get_active_session
    from linebot.v3.messaging import Configuration
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_draft"
    event.source.type = "user"
    event.message.text = "10月15號晚上8點"
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    # 設置 60 秒的有效會話
    register_session(DraftTimeSession("user_test_draft", duration_sec=60))
    
    mock_settings = {"DRAFT_DATE": "2025-01-01"}
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.utils.session_manager.os.path.exists", return_value=True), \
         patch("src.utils.session_manager.os.makedirs") as mock_makedirs, \
         patch("src.utils.session_manager.open", mock_open(read_data=json.dumps(mock_settings))) as m_file, \
         patch("src.llm.llm_agent.LLMAgent.parse_draft_date", return_value={"success": True, "date": "2026-10-15 20:00"}), \
         patch("src.utils.session_manager.reply_text") as mock_reply:
         
        router.route(event, config)
        
        # 驗證會話被清空
        assert get_active_session("user_test_draft") is None
        # 驗證寫入新設定到 settings.json
        assert m_file().write.called
        # 驗證回覆包含標準成功字串
        mock_reply.assert_called_once_with(event, config, "✅ 成功將選秀時間修改為：2026-10-15 20:00")

def test_intent_router_intercept_draft_session_failure():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, DraftTimeSession, get_active_session
    from linebot.v3.messaging import Configuration
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_draft_fail"
    event.source.type = "user"
    event.message.text = "忘記了"
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    register_session(DraftTimeSession("user_test_draft_fail", duration_sec=60))
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.llm.llm_agent.LLMAgent.parse_draft_date", return_value={"success": False, "date": None}), \
         patch("src.utils.session_manager.reply_text") as mock_reply:
         
        router.route(event, config)
        
        # 驗證會話依然存在 (解析失敗不清除會話)
        assert get_active_session("user_test_draft_fail") is not None
        # 驗證回覆警告字串
        mock_reply.assert_called_once()
        args, kwargs = mock_reply.call_args
        assert "無法解析" in args[2] or "格式" in args[2] or "請重新輸入" in args[2]


def test_intent_router_prize_session_text_interception():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, PrizeSession, get_active_session
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_prize_text"
    event.source.type = "user"
    event.message.text = "普通文字訊息"
    config = MagicMock()
    
    register_session(PrizeSession("user_prize_text", duration_sec=60))
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        assert get_active_session("user_prize_text") is not None
        mock_reply.assert_called_once_with(
            event, config, "⚠️ 設置獎金模式中，請傳送獎金圖片，或輸入 # 取消設定。"
        )
        
    event.message.text = "#"
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        assert get_active_session("user_prize_text") is None
        mock_reply.assert_called_once_with(event, config, "已取消設定。")

def test_intent_router_route_image():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, PrizeSession, clear_active_session
    from src.handlers.set_prize_handler import SetPrizeHandler
    
    dispatcher = CommandDispatcher()
    mock_handler = MagicMock(spec=SetPrizeHandler)
    dispatcher.register(mock_handler)
    
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_prize_image"
    event.message.id = "image_msg_123"
    config = MagicMock()
    
    register_session(PrizeSession("user_prize_image", duration_sec=60))
    
    with patch("src.handlers.intent_router.ApiClient"),          patch("linebot.v3.messaging.MessagingApiBlob") as mock_blob_class:
        
        mock_blob = MagicMock()
        mock_blob.get_message_content.return_value = b"image_data"
        mock_blob_class.return_value = mock_blob
        
        router.route_image(event, config)
        
        mock_blob.get_message_content.assert_called_once_with("image_msg_123")
        mock_handler.handle_image.assert_called_once_with(event, config, b"image_data")
        
    clear_active_session("user_prize_image")


def test_should_process_unbound_silence():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, clear_active_session, NicknameSession, LeagueIdSession
    from linebot.v3.messaging import Configuration
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    config = Configuration()
    
    # 模擬為未綁定聯賽 ID
    with patch("src.config.load_config", return_value={"LEAGUE_ID": None}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": None}):
        # 1. 驗證放行指令
        event_setup = create_mock_event("#設置")
        assert router.should_process(event_setup, config) is True
        
        event_my_id = create_mock_event("#我的ID")
        assert router.should_process(event_my_id, config) is True
        
        event_setup_league = create_mock_event("#設置聯盟ID 12345")
        assert router.should_process(event_setup_league, config) is True
        
        # 2. 驗證活動中的會話
        event_session = create_mock_event("我的暱稱", chat_type="user")
        event_session.source.user_id = "user_test_unbound"
        register_session(NicknameSession("user_test_unbound", "team_1", duration_sec=60))
        try:
            assert router.should_process(event_session, config) is True
        finally:
            clear_active_session("user_test_unbound")

        # 驗證活動中的聯盟 ID 會話
        event_league_session = create_mock_event("12345", chat_type="user")
        event_league_session.source.user_id = "user_test_unbound"
        register_session(LeagueIdSession("user_test_unbound", "nba", duration_sec=60))
        try:
            assert router.should_process(event_league_session, config) is True
        finally:
            clear_active_session("user_test_unbound")
            
        # 3. 驗證攔截指令
        event_start = create_mock_event("#開季")
        assert router.should_process(event_start, config) is False
        
        event_standing = create_mock_event("#戰績")
        assert router.should_process(event_standing, config) is False
        
        # 4. 驗證普通自然語言閒聊
        event_chat = create_mock_event("今天天氣真好", chat_type="user")
        assert router.should_process(event_chat, config) is False
        
        # 5. 驗證白名單管理員放行幫助指令
        with patch("src.utils.security.security_manager") as mock_sec:
            event_help = create_mock_event("#幫助")
            event_help.source.user_id = "user_admin"
            
            # 白名單 + 幫助指令 -> 放行
            mock_sec.is_whitelisted.return_value = True
            assert router.should_process(event_help, config) is True
            
            # 非白名單 + 幫助指令 -> 攔截
            mock_sec.is_whitelisted.return_value = False
            assert router.should_process(event_help, config) is False
            
            # 白名單 + 非幫助指令（例如 #戰績） -> 攔截
            mock_sec.is_whitelisted.return_value = True
            event_not_help = create_mock_event("#戰績")
            event_not_help.source.user_id = "user_admin"
            assert router.should_process(event_not_help, config) is False


def test_intent_router_league_id_session():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, LeagueIdSession, get_active_session, clear_active_session
    from linebot.v3.messaging import Configuration
    
    dispatcher = MagicMock()
    def side_effect(*args, **kwargs):
        clear_active_session("user_test_league_session")
    dispatcher.handle.side_effect = side_effect

    router = IntentRouter(dispatcher)
    config = Configuration()
    
    event = create_mock_event("18457", chat_type="user")
    event.source.user_id = "user_test_league_session"
    
    register_session(LeagueIdSession("user_test_league_session", "nba", duration_sec=60))
    
    try:
        router.route(event, config)
        # 驗證 session 被清除
        assert get_active_session("user_test_league_session") is None
        # 驗證 dispatcher 被呼叫，且 event.message.text 被重寫為 #設置聯盟ID 18457
        dispatcher.handle.assert_called_once_with(event, config)
        assert event.message.text == "#設置聯盟ID 18457"
    finally:
        clear_active_session("user_test_league_session")


def test_intent_router_should_process_setting_aliases(mocker):
    # Setup intent router
    from src.handlers.intent_router import IntentRouter
    from src.handlers.dispatcher import CommandDispatcher
    dispatcher = mocker.MagicMock(spec=CommandDispatcher)
    router = IntentRouter(dispatcher)
    
    # Mock configuration to return empty LEAGUE_ID
    mocker.patch("src.config.load_config", return_value={"LEAGUE_ID": None})
    mocker.patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": None})
    
    # Test each alias
    for cmd in ["#設定", "#Setting", "#setting", "#設置"]:
        event = mocker.MagicMock()
        event.message.text = cmd
        event.source.user_id = "user_123"
        
        # Should return True since it is in allowed list
        assert router.should_process(event, mocker.MagicMock()) is True


def test_intent_router_intercept_season_session_success():
    import json
    from unittest.mock import mock_open
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, SeasonStartTimeSession, get_active_session
    from linebot.v3.messaging import Configuration
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_season"
    event.source.type = "user"
    event.message.text = "10月22號早上8點"
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    register_session(SeasonStartTimeSession("user_test_season", duration_sec=60))
    
    mock_settings = {"SEASON_START_DATE": "2025-01-01"}
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.utils.session_manager.os.path.exists", return_value=True), \
         patch("src.utils.session_manager.os.makedirs") as mock_makedirs, \
         patch("src.utils.session_manager.open", mock_open(read_data=json.dumps(mock_settings))) as m_file, \
         patch("src.llm.llm_agent.LLMAgent.parse_draft_date", return_value={"success": True, "date": "2026-10-22 08:00"}), \
         patch("src.utils.session_manager.reply_text") as mock_reply:
         
        router.route(event, config)
        
        # 驗證會話被清空
        assert get_active_session("user_test_season") is None
        # 驗證寫入新設定到 settings.json
        assert m_file().write.called


def test_intent_router_intercept_season_session_failure():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, SeasonStartTimeSession, get_active_session
    from linebot.v3.messaging import Configuration
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_test_season_fail"
    event.source.type = "user"
    event.message.text = "不知道"
    
    config = Configuration()
    config.access_token = "dummy_access_token"
    
    register_session(SeasonStartTimeSession("user_test_season_fail", duration_sec=60))
    
    with patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}), \
         patch("src.llm.llm_agent.LLMAgent.parse_draft_date", return_value={"success": False, "date": None}), \
         patch("src.utils.session_manager.reply_text") as mock_reply:
         
        router.route(event, config)
        
        # 驗證會話依然存在 (解析失敗不清除會話)
        assert get_active_session("user_test_season_fail") is not None
        # 驗證回覆警告字串
        mock_reply.assert_called_once()
        args, kwargs = mock_reply.call_args
        assert "無法解析" in args[2] or "格式" in args[2] or "請重新輸入" in args[2]


def test_intent_router_add_manager_flow():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, get_active_session, AddManagerSession
    from linebot.v3.messaging import Configuration
    from unittest.mock import patch, MagicMock
    
    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)
    
    event = MagicMock()
    event.source.user_id = "user_mgr_test"
    event.source.type = "user"
    config = Configuration()
    config.access_token = "dummy"

    # 1. 測試輸入 "#" 取消
    sess = AddManagerSession("user_mgr_test", duration_sec=60)
    register_session(sess)
    event.message.text = "#"
    with patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        assert get_active_session("user_mgr_test") is None
        mock_reply.assert_called_once_with(event, config, "已取消新增管理員。")

    # 2. 測試 Step 1: 格式錯誤
    sess = AddManagerSession("user_mgr_test", duration_sec=60)
    register_session(sess)
    event.message.text = "invalid_id"
    with patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        active = get_active_session("user_mgr_test")
        assert active is not None
        assert active.step == 1
        mock_reply.assert_called_once()
        assert "格式錯誤" in mock_reply.call_args[0][2]

    # 3. 測試 Step 1: 成功，進到 Step 2
    sess = AddManagerSession("user_mgr_test", duration_sec=60)
    register_session(sess)
    valid_id = "U" + "a" * 32
    event.message.text = valid_id
    with patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        active = get_active_session("user_mgr_test")
        assert active is not None
        assert active.step == 2
        assert active.target_id == valid_id
        mock_reply.assert_called_once_with(event, config, "請在 60 秒內輸入該管理員的方便識別名稱（例如：小明），或輸入 # 取消：")

    # 4. 測試 Step 2: 名字為空
    sess = AddManagerSession("user_mgr_test", duration_sec=60)
    sess.step = 2
    sess.target_id = valid_id
    register_session(sess)
    event.message.text = "   "
    with patch("src.utils.session_manager.reply_text") as mock_reply:
        router.route(event, config)
        active = get_active_session("user_mgr_test")
        assert active is not None
        assert active.step == 2
        mock_reply.assert_called_once()
        assert "名稱不能為空" in mock_reply.call_args[0][2]

    # 5. 測試 Step 2: 成功加入管理員
    sess = AddManagerSession("user_mgr_test", duration_sec=60)
    sess.step = 2
    sess.target_id = valid_id
    register_session(sess)
    event.message.text = "小華"
    with patch("src.utils.session_manager.reply_text") as mock_reply,          patch("src.utils.security.security_manager.add_manager", return_value=True) as mock_add:
        router.route(event, config)
        mock_add.assert_called_once_with(valid_id, "小華")
        assert get_active_session("user_mgr_test") is None
        mock_reply.assert_called_once_with(event, config, f"✅ 成功將管理員 小華 ({valid_id}) 加入全域管理員名單。")


def test_intent_router_add_whitelist_flow():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import register_session, get_active_session, AddWhitelistSession
    from linebot.v3.messaging import Configuration
    from unittest.mock import patch, MagicMock

    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)

    event = MagicMock()
    event.source.user_id = "user_wl_test"
    event.source.type = "user"
    config = Configuration()
    config.access_token = "dummy"

    # Mock manager check
    with patch("src.utils.security.security_manager.is_super_admin", return_value=True),          patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}):
        
        # 1. 測試指令 #新增白名單成員 起始會話
        event.message.text = "#新增白名單成員"
        with patch.object(router, "reply_text") as mock_reply:
            router.route(event, config)
            sess = get_active_session("user_wl_test")
            assert sess is not None
            assert isinstance(sess, AddWhitelistSession)
            assert sess.step == 1
            mock_reply.assert_called_once_with(
                event, config, "請在 60 秒內輸入欲新增的白名單成員 LINE ID（例如：U123456...），或輸入 # 取消："
            )

        # 2. 測試輸入 "#" 取消
        sess = AddWhitelistSession("user_wl_test", duration_sec=60)
        register_session(sess)
        event.message.text = "#"
        with patch("src.utils.session_manager.reply_text") as mock_reply:
            router.route(event, config)
            assert get_active_session("user_wl_test") is None
            mock_reply.assert_called_once_with(event, config, "已取消新增成員。")

        # 3. 測試 Step 1: 格式錯誤
        sess = AddWhitelistSession("user_wl_test", duration_sec=60)
        register_session(sess)
        event.message.text = "invalid_id"
        with patch("src.utils.session_manager.reply_text") as mock_reply:
            router.route(event, config)
            active = get_active_session("user_wl_test")
            assert active is not None
            assert active.step == 1
            mock_reply.assert_called_once()
            assert "格式錯誤" in mock_reply.call_args[0][2]

        # 4. 測試 Step 1: 成功，進到 Step 2
        sess = AddWhitelistSession("user_wl_test", duration_sec=60)
        register_session(sess)
        valid_id = "U" + "b" * 32
        event.message.text = valid_id
        with patch("src.utils.session_manager.reply_text") as mock_reply:
            router.route(event, config)
            active = get_active_session("user_wl_test")
            assert active is not None
            assert active.step == 2
            assert active.target_id == valid_id
            mock_reply.assert_called_once_with(
                event, config, "請在 60 秒內輸入該成員的方便識別名稱（例如：大雄），或輸入 # 取消："
            )

        # 5. 測試 Step 2: 名字為空
        sess = AddWhitelistSession("user_wl_test", duration_sec=60)
        sess.step = 2
        sess.target_id = valid_id
        register_session(sess)
        event.message.text = "   "
        with patch("src.utils.session_manager.reply_text") as mock_reply:
            router.route(event, config)
            active = get_active_session("user_wl_test")
            assert active is not None
            assert active.step == 2
            mock_reply.assert_called_once()
            assert "名稱不能為空" in mock_reply.call_args[0][2]

        # 6. 測試 Step 2: 成功加入白名單成員
        sess = AddWhitelistSession("user_wl_test", duration_sec=60)
        sess.step = 2
        sess.target_id = valid_id
        register_session(sess)
        event.message.text = "大雄"
        with patch("src.utils.session_manager.reply_text") as mock_reply,              patch("src.utils.security.security_manager.add_to_league_whitelist", return_value=True) as mock_add:
            router.route(event, config)
            mock_add.assert_called_once_with("123", valid_id, "大雄")
            assert get_active_session("user_wl_test") is None
            mock_reply.assert_called_once_with(
                event, config, f"✅ 成功將成員 大雄 ({valid_id}) 加入此聯盟的白名單成員。"
            )


def test_intent_router_remove_whitelist_flow():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from linebot.v3.messaging import Configuration
    from unittest.mock import patch, MagicMock

    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)

    event = MagicMock()
    event.source.user_id = "user_wl_test"
    event.source.type = "user"
    config = Configuration()
    config.access_token = "dummy"

    # Mock manager check
    with patch("src.utils.security.security_manager.is_super_admin", return_value=True),          patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}),          patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "123"}):

        # 1. 測試 #移除白名單成員：目前無成員
        event.message.text = "#移除白名單成員"
        with patch.object(router, "reply_text") as mock_reply,              patch("src.utils.security.security_manager._load_json", return_value={}):
            router.route(event, config)
            mock_reply.assert_called_once_with(event, config, "ℹ️ 目前此聯盟無任何白名單成員。")

        # 2. 測試 #移除白名單成員：有成員，渲染 Flex
        valid_id = "U" + "b" * 32
        mock_roles = {
            "123": {
                "manager": "mgr_id",
                "whitelist": {
                    valid_id: "大雄"
                }
            }
        }
        event.message.text = "#移除白名單成員"
        with patch.object(router, "reply_flex") as mock_reply,              patch("src.utils.security.security_manager._load_json", return_value=mock_roles):
            router.route(event, config)
            mock_reply.assert_called_once()
            args = mock_reply.call_args[0]
            assert args[2] == "移除白名單成員選單"
            # 驗證按鈕標籤與指令
            buttons = args[3]["body"]["contents"][1]["contents"]
            assert buttons[0]["action"]["label"] == "大雄"
            assert buttons[0]["action"]["text"] == f"#確切移除白名單 {valid_id}"

        # 3. 測試 #確切移除白名單
        event.message.text = f"#確切移除白名單 {valid_id}"
        with patch.object(router, "reply_text") as mock_reply,              patch("src.utils.security.security_manager._load_json", return_value=mock_roles),              patch("src.utils.security.security_manager.remove_from_league_whitelist", return_value=True) as mock_remove:
            router.route(event, config)
            mock_remove.assert_called_once_with("123", valid_id)
            mock_reply.assert_called_once_with(
                event, config, "✅ 成功將成員 大雄 移出白名單。"
            )


@patch('src.handlers.intent_router.IntentRouter._get_bot_user_id', return_value='bot_user_id_123')
@patch('src.llm.llm_agent.LLMAgent.analyze_intent')
def test_router_strips_custom_bot_mention_before_llm_analysis(mock_analyze, mock_get_bot_id):
    dispatcher = MagicMock()
    router = IntentRouter(dispatcher)
    mock_analyze.return_value = {"is_command": True, "command_text": "#球員 Toumani Camara", "reply_text": None}
    config = MagicMock()

    # 1. LINE official mentionees with index & length for "@StinkyTurtle"
    event_with_span = create_mock_event(
        "@StinkyTurtle 照相機數據來一下",
        chat_type="group",
        mentionees=[{"type": "user", "user_id": "bot_user_id_123"}],
    )
    event_with_span.message.mention.mentionees[0].index = 0
    event_with_span.message.mention.mentionees[0].length = len("@StinkyTurtle")

    router.route(event_with_span, config)
    mock_analyze.assert_called_once_with("照相機數據來一下", dispatcher=dispatcher)

    # 2. Mentionee without integer index/length (e.g. mocked object) still strips leading @StinkyTurtle
    mock_analyze.reset_mock()
    event_without_span = create_mock_event(
        "@StinkyTurtle 自以為是GOAL那位老人的數據",
        chat_type="group",
        mentionees=[{"type": "user", "user_id": "bot_user_id_123"}],
    )
    router.route(event_without_span, config)
    mock_analyze.assert_called_once_with("自以為是GOAL那位老人的數據", dispatcher=dispatcher)


def test_whitelist_handler_and_intent_router_cleanup():
    from src.handlers.whitelist_handler import WhitelistHandler
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.utils.session_manager import get_active_session, clear_active_session, AddWhitelistSession
    from linebot.v3.messaging import Configuration

    # 1. Verify dead code methods are removed from IntentRouter
    assert not hasattr(IntentRouter, "_update_team_nickname")
    assert not hasattr(IntentRouter, "_update_league_settings")

    # 2. Verify WhitelistHandler standalone contract
    handler = WhitelistHandler()
    assert handler.exclude_from_llm is True
    assert handler.can_handle("#新增白名單成員") is True
    assert handler.can_handle("#移除白名單成員") is True
    assert handler.can_handle("#確切移除白名單 U123456") is True
    assert handler.can_handle("#確切移除白名單 ") is False
    assert handler.can_handle("#戰績") is False

    config = Configuration()
    config.access_token = "dummy"

    # 2a. Non-manager is silently ignored
    event = create_mock_event("#新增白名單成員", chat_type="user")
    event.source.user_id = "U_non_manager"
    clear_active_session("U_non_manager")
    with patch("src.utils.security.security_manager.is_super_admin", return_value=False), \
         patch("src.utils.security.security_manager.is_league_manager", return_value=False), \
         patch.object(handler, "reply_text") as mock_reply:
        handler.execute(event, config)
        assert get_active_session("U_non_manager") is None
        mock_reply.assert_not_called()

    # 2b. League manager can start AddWhitelistSession, render remove menu, and remove member via get_league_whitelist
    event.source.user_id = "U_league_mgr"
    clear_active_session("U_league_mgr")
    with patch("src.utils.security.security_manager.is_super_admin", return_value=False), \
         patch("src.utils.security.security_manager.is_league_manager", return_value=True), \
         patch("src.config.load_config", return_value={"LEAGUE_ID": "123"}):
        try:
            event.message.text = "#新增白名單成員"
            with patch.object(handler, "reply_text") as mock_reply:
                handler.execute(event, config)
                sess = get_active_session("U_league_mgr")
                assert isinstance(sess, AddWhitelistSession)
                mock_reply.assert_called_once()
        finally:
            clear_active_session("U_league_mgr")

        target_id = "U" + "c" * 32
        event.message.text = "#移除白名單成員"
        with patch("src.utils.security.security_manager.get_league_whitelist", return_value={target_id: "胖虎"}) as mock_get_wl, \
             patch.object(handler, "reply_flex") as mock_flex:
            handler.execute(event, config)
            mock_get_wl.assert_called_once_with("123")
            mock_flex.assert_called_once()
            assert mock_flex.call_args[0][2] == "移除白名單成員選單"

        event.message.text = f"#確切移除白名單 {target_id}"
        with patch("src.utils.security.security_manager.get_league_whitelist", return_value={target_id: "胖虎"}) as mock_get_wl, \
             patch("src.utils.security.security_manager.remove_from_league_whitelist", return_value=True) as mock_rm, \
             patch.object(handler, "reply_text") as mock_reply:
            handler.execute(event, config)
            mock_get_wl.assert_called_once_with("123")
            mock_rm.assert_called_once_with("123", target_id)
            mock_reply.assert_called_once_with(event, config, "✅ 成功將成員 胖虎 移出白名單。")

    # 3. Verify dispatcher with registered WhitelistHandler routes through CommandDispatcher
    dispatcher = CommandDispatcher()
    dispatcher.register(handler)
    assert "#新增白名單成員" not in dispatcher.get_all_instruction_descs()


def test_normalize_routed_command_llm_roster_matching():
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter

    dispatcher = CommandDispatcher()
    router = IntentRouter(dispatcher)

    # 確保已移除寫死字典 _COMMON_MANAGER_TRANSLITERATIONS
    assert not hasattr(IntentRouter, "_COMMON_MANAGER_TRANSLITERATIONS")

    mock_roster = {
        "1": "韋哥",
        "2": "Andy",
        "3": "Serjinler",
        "4": "Jason",
        "5": "陳威",
        "6": "胡哲",
        "7": "Covi",
        "8": "李多慧附屬籃球隊",
    }

    def fake_llm_roster_resolve(candidate, roster_names=None):
        llm_simulated_map = {
            "安迪": "Andy",
            "傑森": "Jason",
            "摳比": "Covi",
            "瑟金勒": "Serjinler",
        }
        return llm_simulated_map.get(candidate)

    with patch.object(router, "_load_team_mapping", return_value=mock_roster), \
         patch.object(router.llm_agent, "resolve_manager_from_roster", side_effect=fake_llm_roster_resolve) as mock_llm_resolve:
        # 1. 字面未命中清冊時，自動透過 LLM 對齊清冊官方名稱 (#積分 / #對戰 / #比分 / #玩家 / #傷兵)
        assert router._normalize_routed_command("#積分 安迪") == "#積分 Andy"
        assert router._normalize_routed_command("#對戰 瑟金勒") == "#對戰 Serjinler"
        assert router._normalize_routed_command("#比分 傑森 W2") == "#比分 Jason W2"
        assert router._normalize_routed_command("#上週對戰 安迪") == "#上週對戰 Andy"
        assert router._normalize_routed_command("#玩家 安迪 昨天") == "#玩家 Andy 昨天"
        assert router._normalize_routed_command("#傷兵 安迪") == "#傷兵 Andy"
        assert router._normalize_routed_command("#積分 摳比") == "#積分 Covi"
        assert mock_llm_resolve.called

        # 2. 大小寫不一致直接字面校準為清冊標準名稱（不需額外呼叫 LLM）
        mock_llm_resolve.reset_mock()
        assert router._normalize_routed_command("#積分 andy") == "#積分 Andy"
        assert router._normalize_routed_command("#對戰 covi") == "#對戰 Covi"
        mock_llm_resolve.assert_not_called()

        # 3. 唯一長隊名簡稱直接校準為清冊完整名稱（不需額外呼叫 LLM）
        assert router._normalize_routed_command("#對戰 李多慧") == "#對戰 李多慧附屬籃球隊"
        assert router._normalize_routed_command("#積分 李多慧") == "#積分 李多慧附屬籃球隊"
        mock_llm_resolve.assert_not_called()

        # 4. 不在聯賽清冊內的名稱（如「安溝」僅首字同音但尾音完全不同、或 NBA 球員綽號「泳池」，LLM 皆回傳 None）被轉為 #玩家 時，自動改派為 #球員
        assert router._normalize_routed_command("#玩家 安溝") == "#球員 安溝"
        assert router._normalize_routed_command("#玩家 泳池") == "#球員 泳池"


def test_intent_router_prompt_guards_against_subjective_chitchat_and_enforces_roster():
    from src.llm.prompts.intent_router_prompt import SYSTEM_PROMPT

    assert "covi這季還有機會嗎？" in SYSTEM_PROMPT
    assert "安迪積分" in SYSTEM_PROMPT
    assert "#積分 Andy" in SYSTEM_PROMPT


