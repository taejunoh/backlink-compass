from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from scripts import landing, mentions, project, research


class InitialResponse(TestCase):
    url = 'https://target.example/page'

    def parse(self, head, header=''):
        headers = Message()
        headers.add_header('X-Robots-Tag', header)
        response = type('Response', (), {'headers': headers})()
        html = '<html><head>' + head + '</head><body>Public guide</body></html>'
        with patch.object(landing.verify_links, 'read_html', return_value=html):
            return landing.inspect(response, self.url)

    def test_noindex_and_canonical(self):
        tag = '<link rel="canonical" href="/page">'
        ok = self.parse(tag)
        self.assertEqual(ok, dict(html='text', canonical='self', noindex=False))
        with patch.object(self, 'url', 'https://target.example/'):
            self.assertEqual(self.parse('<link rel="canonical" href="https://TARGET.example:443">')["canonical"], "self")
            self.assertEqual(self.parse('<link rel="canonical" href="https://target.example/?a=1">')["canonical"], "other")
        self.assertTrue(self.parse(tag, 'Googlebot: noindex, follow')['noindex'])
        self.assertFalse(self.parse(tag, 'otherbot: noindex')['noindex'])
        self.assertTrue(self.parse('<meta name="robots" content="none">')['noindex'])
        self.assertEqual(self.parse(tag.replace('/page', '/other'))['canonical'], 'other')
        self.assertEqual(self.parse(tag+tag)['canonical'], 'invalid')
        self.assertEqual(self.parse('')['canonical'], 'missing')

    def test_robots_scope_and_unknown(self):
        rows = [dict(url=self.url, status=200), dict(url='https://www.target.example/', status=403)]
        states = landing.assess(rows, {'target.example':'User-agent: *\nDisallow: /page'})
        self.assertEqual([s['robots'] for s in states], ['disallow', 'unknown'])
        self.assertIn('noindex 미확인', '\n'.join(landing.render(states, 'ko')))

    def test_domain_with_no_known_links(self):
        with TemporaryDirectory() as td, patch.object(research.sitemaps, 'fetch', side_effect=TimeoutError), \
                patch.object(research.reclaim, 'probe', return_value={'url':'https://target.example/','status':403}) as fetch:
            result = research.run('target.example', {}, Path(td)/'out', homepage=True)
            fetch.assert_called_once_with('https://target.example/', 'target.example')
            self.assertEqual(result['landing'][0]['status'],403)
            self.assertIsNone(result['recovery'])

    def test_aliases_and_repositories(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            config=dict(site='target.example',brand='RepoFinch',aliases=['핀치','Kit','team/compass'],
                        ambiguous_aliases=['Kit'],pages=[])
            for i,text in enumerate(['Repo Finch','repo-finch','핀치는','team/compass','Kit','Kit and RepoFinch','RepoFinchesque']):
                filename=f'{i}.html'
                (root/filename).write_text('<html><body>'+text+'</body></html>')
                config['pages'].append(dict(url=f'https://source.example/{i}',html=filename,status=200))
            project.save(root/'input.json',config)
            rows=mentions.scan(root/'input.json')['pages']
            self.assertEqual([r['state'] for r in rows], ['unlinked']*6+['absent'])
            self.assertEqual([i for i,r in enumerate(rows) if r.get('ambiguous')],[4])
            self.assertEqual(rows[5]['match'],'RepoFinch')

    def test_passive_script_and_active_challenge(self):
        from scripts import verify_links
        html = '<body>Useful guide<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=abc"></script></body>'
        self.assertIsNone(verify_links.CHALLENGE.search(html))
        self.assertTrue(verify_links.CHALLENGE.search('<title>Just a moment...</title>'+html))
        self.assertTrue(verify_links.CHALLENGE.search('/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1'))

    def test_alias_only_still_checks_explicit_site(self):
        old = dict(url='https://target.example/', status=307, state='external_redirect',
                   location='https://www.target.example/')
        with TemporaryDirectory() as td, patch.object(research.sitemaps,'fetch',side_effect=TimeoutError), \
                patch.object(research,'destinations',return_value=dict(destinations=[old])), \
                patch.object(research.reclaim,'probe',return_value=dict(url=old['location'],status=200)) as fetch, \
                patch.object(research,'validate'),patch.object(research,'verify_saved'),patch.object(research,'render',return_value=''):
            result=research.run('www.target.example',{},Path(td)/'out',homepage=True)
            fetch.assert_called_once_with(old['location'],'www.target.example')
            self.assertEqual([p['status'] for p in result['landing']],[307,200])
