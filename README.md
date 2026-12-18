# One Pace Addon Subs

This repo hosts the subtitles used by the [One Pace Addon](https://onepace.e6ip.com).

The subtitles come from the [One Pace subtitles repo](https://github.com/one-pace/one-pace-public-subtitles) and are processed into external ASS tracks, keeping their original styling and fonts.

## How it works

A GitHub Action runs every 6 hours to check for new or updated subtitles. Only changed files are processed.

Some animation and drawing data is removed to reduce file sizes, while dialogue, signs and styling are kept.

The generated subtitles are stored in `meta/subs/`, and `meta/subtitles.json` is used by the addon to find them.

## Languages

Currently supports 15 languages, though coverage varies by language.

For missing languages or to help improve coverage, see [One Pace recruitment](https://onepace.net/en/recruitment).

## External subtitles

Some episodes without One Pace subtitles use tracks from Shaved Egghead and Kuma Cut instead. These are only used to fill gaps and do not replace existing One Pace tracks.

See [external/README.md](external/README.md) for more details.

## Running locally

```bash
pip install pysubs2
python subs.py
```

The script automatically reads the arc mapping from [6ip/onepace-streams](https://github.com/6ip/onepace-streams).

## Credits

Most of these subtitles, along with the opening and ending lyrics, come from the [One Pace public subtitles repository](https://github.com/one-pace/one-pace-public-subtitles) and its translators.

The Shaved Egghead and Kuma Cut tracks were made by Kanes31 and Rai. They are included only to fill episodes without One Pace subtitles and are not One Pace releases.

## License

The code is licensed under MIT. This does not apply to the subtitle files, which remain the work of their original creators and translators.