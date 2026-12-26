import { defineConfig } from 'vitepress'

export default defineConfig({
    title: "NanaSQLite",
    description: "Ultra-fast SQLite dict wrapper for Python",
    base: '/',
    head: [
        ['link', { rel: 'icon', href: '/logo.svg' }]
    ],
    themeConfig: {
        logo: '/logo.svg',
        nav: [
            { text: 'ホーム', link: '/' },
            { text: 'ガイド', link: '/guide' },
            { text: 'APIリファレンス', link: '/api_sync' }
        ],
        sidebar: [
            {
                text: 'はじめに',
                items: [
                    { text: '導入ガイド', link: '/guide' },
                    { text: 'クイックリファレンス', link: '/quick_reference' },
                    { text: 'NanaSQLite 1.8.0 への移行', link: '/upgrade_1_8' },
                    { text: '変更履歴 (Changelog)', link: '/changelog' }
                ]
            },
            {
                text: '基本機能',
                items: [
                    { text: '非同期サポート', link: '/async_guide' },
                    { text: 'トランザクション', link: '/transaction_guide' },
                    { text: 'RC2 の使い分けと移行', link: '/rc2' },
                    { text: '大量データと受付制御', link: '/scale_options' },
                    { text: 'スナップショット読み取り', link: '/snapshot_reads' },
                    { text: 'JSON バックエンドの選択', link: '/json_compatibility' },
                    { text: 'バリデーション', link: '/validation_guide' },
                    { text: '究極のフック (Ultimate Hooks)', link: '/hooks_guide' },
                    { text: 'エラーハンドリング', link: '/error_handling' }
                ]
            },
            {
                text: '高度な機能',
                items: [
                    { text: 'キャッシュ戦略', link: '/cache_strategies' },
                    { text: '暗号化', link: '/encryption_guide' },
                    { text: 'V2 アーキテクチャ', link: '/v2_architecture' }
                ]
            },
            {
                text: '運用・セキュリティ',
                items: [
                    { text: '性能・最適化', link: '/performance_tuning' },
                    { text: '保存状態・高負荷制御', link: '/operations' },
                    { text: 'ベストプラクティス', link: '/best_practices' },
                    { text: 'セキュリティ監査', link: '/security_audit' }
                ]
            },
            {
                text: 'APIリファレンス',
                items: [
                    { text: 'NanaSQLite (同期)', link: '/api_sync' },
                    { text: 'AsyncNanaSQLite (非同期)', link: '/api_async' },
                    { text: '例外クラス', link: '/exceptions' }
                ]
            }
        ],
        socialLinks: [
            { icon: 'github', link: 'https://github.com/disnana/NanaSQLite' }
        ]
    },
    locales: {
        root: {
            label: '日本語',
            lang: 'ja-JP'
        },
        en: {
            label: 'English',
            lang: 'en-US',
            link: '/en/',
            themeConfig: {
                nav: [
                    { text: 'Home', link: '/en/' },
                    { text: 'Guide', link: '/en/guide' },
                    { text: 'API Reference', link: '/en/api_sync' }
                ],
                sidebar: [
                    {
                        text: 'Getting Started',
                        items: [
                            { text: 'Tutorial', link: '/en/guide' },
                            { text: 'Quick Reference', link: '/en/quick_reference' },
                            { text: 'Upgrading to NanaSQLite 1.8.0', link: '/en/upgrade_1_8' },
                            { text: 'Changelog', link: '/en/changelog' }
                        ]
                    },
                    {
                        text: 'Core Features',
                        items: [
                            { text: 'Async Support', link: '/en/async_guide' },
                            { text: 'Transactions', link: '/en/transaction_guide' },
                            { text: 'Choosing and upgrading to RC2', link: '/en/rc2' },
                            { text: 'Large exports and async admission', link: '/en/scale_options' },
                            { text: 'Snapshot reads', link: '/en/snapshot_reads' },
                            { text: 'JSON backends', link: '/en/json_compatibility' },
                            { text: 'Validation', link: '/en/validation_guide' },
                            { text: 'Ultimate Hooks', link: '/en/hooks_guide' },
                            { text: 'Error Handling', link: '/en/error_handling' }
                        ]
                    },
                    {
                        text: 'Advanced Features',
                        items: [
                            { text: 'Cache Strategies', link: '/en/cache_strategies' },
                            { text: 'Encryption', link: '/en/encryption_guide' },
                            { text: 'V2 Architecture', link: '/en/v2_architecture' }
                        ]
                    },
                    {
                        text: 'Operations & Security',
                        items: [
                            { text: 'Performance Tuning', link: '/en/performance_tuning' },
                            { text: 'Persistence & Load Control', link: '/en/operations' },
                            { text: 'Best Practices', link: '/en/best_practices' },
                            { text: 'Security Audit', link: '/en/security_audit' }
                        ]
                    },
                    {
                        text: 'API Reference',
                        items: [
                            { text: 'NanaSQLite (Sync)', link: '/en/api_sync' },
                            { text: 'AsyncNanaSQLite (Async)', link: '/en/api_async' },
                            { text: 'Exceptions', link: '/en/exceptions' }
                        ]
                    }
                ]
            }
        }
    }
})
