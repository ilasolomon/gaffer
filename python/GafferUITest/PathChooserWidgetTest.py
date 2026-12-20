##########################################################################
#
#  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
#
#  Redistribution and use in source and binary forms, with or without
#  modification, are permitted provided that the following conditions are
#  met:
#
#      * Redistributions of source code must retain the above
#        copyright notice, this list of conditions and the following
#        disclaimer.
#
#      * Redistributions in binary form must reproduce the above
#        copyright notice, this list of conditions and the following
#        disclaimer in the documentation and/or other materials provided with
#        the distribution.
#
#      * Neither the name of John Haddon nor the names of
#        any other contributors to this software may be used to endorse or
#        promote products derived from this software without specific prior
#        written permission.
#
#  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
#  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
#  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
#  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
#  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
#  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
#  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
#  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
#  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
#  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
##########################################################################


import os
import pathlib
import sys
import unittest

import IECore

import Gaffer
import GafferUI

from Qt import QtWidgets
import GafferUITest

class PathChooserWidgetTest( GafferUITest.TestCase ) :

	def testHistory( self ) :

		root = self.temporaryDirectory()
		( root / "a" / "b" ).mkdir( parents = True )
		( root / "c" ).mkdir()

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ) )
		dirPath = widget.directoryPathWidget().getPath()
		back = widget._PathChooserWidget__backButton
		forward = widget._PathChooserWidget__forwardButton

		self.assertFalse( back.getEnabled() )
		self.assertFalse( forward.getEnabled() )

		dirPath.setFromString( ( root / "a" ).as_posix() )
		dirPath.setFromString( ( root / "a" / "b" ).as_posix() )
		self.assertTrue( back.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )
		self.assertTrue( forward.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), root.as_posix() )
		self.assertFalse( back.getEnabled() )

		forward.clickedSignal()( forward )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )

		# Going somewhere new forgets the forward history.
		dirPath.setFromString( ( root / "c" ).as_posix() )
		self.assertFalse( forward.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )

	def testPlacesOnlyForFileSystemPaths( self ) :

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		self.assertTrue( widget._PathChooserWidget__placesWidget.getVisible() )

		widget = GafferUI.PathChooserWidget( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertFalse( widget._PathChooserWidget__placesWidget.getVisible() )

	def testBookmarksDontRepeatLocations( self ) :

		root = self.temporaryDirectory()
		( root / "shots" ).mkdir()

		application = Gaffer.ApplicationRoot( "testApp" )
		bookmarks = GafferUI.Bookmarks.acquire( application )
		bookmarks.add( "Shots", ( root / "shots" ).as_posix() )
		bookmarks.add( "Home", pathlib.Path.home().as_posix() )
		bookmarks.add( "Missing", ( root / "missing" ).as_posix() )
		drive = os.environ.get( "SystemDrive", "C:" ) if os.name == "nt" else None
		if drive :
			bookmarks.add( "Drives/" + drive, drive + "/" )

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ), bookmarks = bookmarks )

		tree = widget._PathChooserWidget__placesWidget._qtWidget()
		sections = {}
		for i in range( tree.topLevelItemCount() ) :
			section = tree.topLevelItem( i )
			sections[section.text( 0 )] = [ section.child( j ).text( 0 ) for j in range( section.childCount() ) ]

		self.assertEqual( sections["Bookmarks"], [ "Shots" ] )
		self.assertIn( "Home", sections["Locations"] )
		if drive :
			self.assertTrue( any( l.startswith( drive ) for l in sections["Locations"] ) )

	def testPlaceChosen( self ) :

		root = self.temporaryDirectory()
		( root / "a" ).mkdir()

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ) )
		widget._PathChooserWidget__placeChosen( ( root / "a" ).as_posix() )
		self.assertEqual( str( widget.directoryPathWidget().getPath() ), ( root / "a" ).as_posix() )
		self.assertEqual( str( widget.getPath() ), ( root / "a" ).as_posix() )

	@unittest.skipIf( os.name != "nt", "Drives exist only on Windows." )
	def testWindowsDrives( self ) :

		module = sys.modules["GafferUI.PathChooserWidget"]
		drives = [ d[0] for d in module._windowsDrives() ]
		self.assertIn( os.environ["SystemDrive"].upper(), drives )

	@unittest.skipIf( os.name != "nt", "Drives exist only on Windows." )
	def testBreadCrumbsShowDrive( self ) :

		path = Gaffer.FileSystemPath( self.temporaryDirectory() )
		crumbs = GafferUI.BreadCrumbsWidget( path )
		rootButton = crumbs._BreadCrumbsWidget__pathButtonContainer[0]
		self.assertEqual( rootButton.getText(), path.root().rstrip( "/" ) )

	def testFileDetails( self ) :

		fileName = self.temporaryDirectory() / "look.mtlx"
		fileName.write_text(
			'<?xml version="1.0"?>\n<materialx version="1.39">\n'
			'  <surfacematerial name="mat1" type="material" />\n'
			'  <surfacematerial name="mat2" type="material" />\n'
			'</materialx>\n'
		)

		preview = GafferUI.FileDetailsPathPreview( Gaffer.FileSystemPath( fileName ) )
		self.assertTrue( preview.isValid() )
		details = dict( preview._load() )
		self.assertEqual( details["Name"], "look.mtlx" )
		self.assertEqual( details["Type"], "MaterialX document" )
		self.assertEqual( details["MaterialX"], "1.39" )
		self.assertEqual( details["Materials"], "mat1, mat2" )

		self.assertFalse( GafferUI.FileDetailsPathPreview( Gaffer.FileSystemPath( fileName.parent ) ).isValid() )

	def __listedNames( self, widget ) :

		listingPath = widget.pathListingWidget().getPath()
		return sorted( c[-1] for c in listingPath.children() )

	def __filterCheckBoxes( self, widget ) :

		filterUI = widget._PathChooserWidget__filterFrame.getChild()
		if filterUI is None :
			return []
		return [ c.text() for c in filterUI._qtWidget().findChildren( QtWidgets.QCheckBox ) ]

	def __setGrouping( self, widget, udims, sequences ) :

		widget._PathChooserWidget__udimCheckBox.setState( udims )
		widget._PathChooserWidget__sequenceCheckBox.setState( sequences )

	def tearDown( self ) :

		# Restore the remembered defaults.
		GafferUI.PathChooserWidget._PathChooserWidget__groupUDIMs = True
		GafferUI.PathChooserWidget._PathChooserWidget__groupSequences = True

		GafferUITest.TestCase.tearDown( self )

	def testUDIMGrouping( self ) :

		directory = self.temporaryDirectory()
		for tile in ( 1001, 1002, 1011 ) :
			( directory / "albedo_{}.png".format( tile ) ).write_bytes( b"x" )
		( directory / "metal_1021.exr" ).write_bytes( b"x" )
		for tile in ( 1001, 1002 ) :
			( directory / "color.{}.png".format( tile ) ).write_bytes( b"x" )
		# Not UDIMs : the tile number must follow a `.` or `_`, and be in the UDIM range.
		( directory / "frame_0999.exr" ).write_bytes( b"x" )
		( directory / "tex1001.exr" ).write_bytes( b"x" )
		( directory / "notes.txt" ).write_bytes( b"x" )
		( directory / "v1001" ).mkdir()

		notUDIMs = [ "frame_0999.exr", "notes.txt", "tex1001.exr", "v1001" ]
		udims = [ "albedo_<UDIM>.png", "color.<UDIM>.png", "metal_<UDIM>.exr" ]

		for includeSequences in ( False, True ) :

			with self.subTest( includeSequences = includeSequences ) :

				path = Gaffer.FileSystemPath( directory, includeSequences = includeSequences )
				path.setFilter( Gaffer.FileSystemPath.createStandardFilter( includeSequenceFilter = includeSequences ) )
				widget = GafferUI.PathChooserWidget( path )

				self.__setGrouping( widget, True, False )
				names = self.__listedNames( widget )
				for name in udims + [ "notes.txt", "v1001" ] :
					self.assertIn( name, names )
				for name in [ "albedo_1001.png", "color.1001.png", "metal_1021.exr", "frame_<UDIM>.exr", "tex<UDIM>.exr" ] :
					self.assertNotIn( name, names )
				self.assertEqual( names, sorted( udims + notUDIMs ) )

				udimPath = [ c for c in widget.pathListingWidget().getPath().children() if c[-1] == "albedo_<UDIM>.png" ][0]
				self.assertTrue( udimPath.isValid() )
				self.assertTrue( udimPath.isLeaf() )
				self.assertEqual( udimPath.property( "fileSystem:udimTiles" ), "1001-1002, 1011" )

				self.__setGrouping( widget, False, False )
				self.assertNotIn( "albedo_<UDIM>.png", self.__listedNames( widget ) )

		# The choice is remembered for the next chooser.
		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( directory ) )
		self.assertFalse( widget._PathChooserWidget__udimCheckBox.getState() )

	def testSequenceGrouping( self ) :

		directory = self.temporaryDirectory()
		for frame in ( 1, 2, 3, 7 ) :
			( directory / "beauty.{:04d}.exr".format( frame ) ).write_bytes( b"x" * frame )
		for frame in ( 1001, 1002 ) :
			( directory / "plate_{}.dpx".format( frame ) ).write_bytes( b"x" )
		# Not sequences : a single frame, version numbers, and a number
		# that isn't a frame number.
		( directory / "single.0001.exr" ).write_bytes( b"x" )
		( directory / "shot_v001.gfr" ).write_bytes( b"x" )
		( directory / "shot_v002.gfr" ).write_bytes( b"x" )
		( directory / "rock_A1_normal.png" ).write_bytes( b"x" )
		( directory / "notes.txt" ).write_bytes( b"x" )

		notSequences = [ "notes.txt", "rock_A1_normal.png", "shot_v001.gfr", "shot_v002.gfr", "single.0001.exr" ]
		frames = [ "beauty.0001.exr", "beauty.0002.exr", "beauty.0003.exr", "beauty.0007.exr", "plate_1001.dpx", "plate_1002.dpx" ]

		# With sequences in the path, as in an ImageReader's file browser.
		path = Gaffer.FileSystemPath( directory, includeSequences = True )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( includeSequenceFilter = True ) )
		widget = GafferUI.PathChooserWidget( path )
		self.assertTrue( widget._PathChooserWidget__sequenceCheckBox.getVisible() )

		# "Group sequences" replaces the standard "Show sequences" filter, which lists
		# frames rather than sequences, so it doesn't turn `rock_A1_normal.png`
		# into a one frame sequence.
		sequenceFilter = [ f for f in path.getFilter().getFilters() if isinstance( f, Gaffer.FileSequencePathFilter ) ][0]
		self.assertTrue( sequenceFilter.getEnabled() )
		self.assertEqual( sequenceFilter.getMode(), Gaffer.FileSequencePathFilter.Keep.Verbose )

		self.__setGrouping( widget, False, True )
		self.assertEqual( self.__listedNames( widget ), sorted( [ "beauty.####.exr", "plate_#.dpx" ] + notSequences ) )

		sequence = [ c for c in widget.pathListingWidget().getPath().children() if c[-1] == "beauty.####.exr" ][0]
		self.assertTrue( sequence.isValid() )
		self.assertTrue( sequence.isLeaf() )
		self.assertEqual( sequence.property( "fileSystem:frameRange" ), "1-3,7" )
		self.assertEqual( sequence.property( "fileSystem:size" ), 1 + 2 + 3 + 7 )

		# A sequence can be chosen.
		widget.pathListingWidget().setSelection( IECore.PathMatcher( [ str( sequence ) ] ) )
		self.assertEqual( widget.getPath()[-1], "beauty.####.exr" )
		self.assertTrue( widget.getPath().isValid() )

		# UDIM grouping comes first, for names that suit it.
		self.__setGrouping( widget, True, True )
		self.assertIn( "plate_<UDIM>.dpx", self.__listedNames( widget ) )
		self.assertIn( "beauty.####.exr", self.__listedNames( widget ) )

		self.__setGrouping( widget, False, False )
		self.assertEqual( self.__listedNames( widget ), sorted( frames + notSequences ) )

		# Without sequences in the path, as in Gaffer's Open dialogue or a texture's
		# file browser, a sequence couldn't be chosen. So frames aren't grouped, and
		# the check box is hidden.
		path = Gaffer.FileSystemPath( directory )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter() )
		widget = GafferUI.PathChooserWidget( path )
		self.assertFalse( widget._PathChooserWidget__sequenceCheckBox.getVisible() )

		self.__setGrouping( widget, False, True )
		self.assertEqual( self.__listedNames( widget ), sorted( frames + notSequences ) )

		# The check box comes back with a path that includes sequences.
		path = Gaffer.FileSystemPath( directory, includeSequences = True )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( includeSequenceFilter = True ) )
		widget.setPath( path )
		self.assertTrue( widget._PathChooserWidget__sequenceCheckBox.getVisible() )
		self.assertIn( "beauty.####.exr", self.__listedNames( widget ) )

	def testFilterCheckBoxes( self ) :

		directory = self.temporaryDirectory()
		( directory / "a.gfr" ).write_bytes( b"x" )
		( directory / "b.exr" ).write_bytes( b"x" )

		path = Gaffer.FileSystemPath( directory, includeSequences = True )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( [ "gfr" ], includeSequenceFilter = True ) )
		widget = GafferUI.PathChooserWidget( path )

		# The on/off filters are check boxes in the top row, before the grouping check boxes.
		# "Show sequences" isn't one of them, as "Group sequences" takes its place.
		row = widget._PathChooserWidget__groupingRow._qtWidget()
		checkBoxes = [ c for c in row.findChildren( QtWidgets.QCheckBox ) ]
		self.assertEqual(
			[ c.text() for c in checkBoxes ],
			[ "Show only .gfr files", "Show hidden files", "Group UDIMs", "Group sequences" ]
		)
		# They're all drawn as plain check boxes, which show their state more clearly
		# than switches.
		for c in checkBoxes :
			self.assertNotEqual( c.property( "gafferDisplayMode" ), "Switch" )

		# Only the search field is left at the bottom.
		bottom = widget._PathChooserWidget__filterFrame.getChild()
		self.assertIsInstance( bottom, GafferUI.MatchPatternPathFilterWidget )
		self.assertEqual( [ c.text() for c in bottom._qtWidget().findChildren( QtWidgets.QCheckBox ) if c.isVisibleTo( bottom._qtWidget() ) ], [] )

		# The checkBoxes still control the filters.
		self.assertEqual( self.__listedNames( widget ), [ "a.gfr" ] )
		checkBoxes[0].click()
		self.assertEqual( self.__listedNames( widget ), [ "a.gfr", "b.exr" ] )

		# Paths other than file system paths keep the standard filter UI.
		widget = GafferUI.PathChooserWidget( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertEqual( widget._PathChooserWidget__filterCheckBoxRow[:], [] )

	def testGroupingOnlyForFileSystemPaths( self ) :

		widget = GafferUI.PathChooserWidget( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertFalse( widget._PathChooserWidget__groupingRow.getVisible() )
		self.assertEqual( self.__listedNames( widget ), [ "a" ] )

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		self.assertTrue( widget._PathChooserWidget__groupingRow.getVisible() )

	def testFolderIcons( self ) :

		directory = self.temporaryDirectory()
		( directory / "folder" ).mkdir()
		( directory / "file.exr" ).write_bytes( b"x" )

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( directory ) )
		column = widget.pathListingWidget().getColumns()[0]
		self.assertIs( column, GafferUI.PathListingWidget.defaultFileSystemNameColumn )
		self.assertEqual( column.headerData( widget.pathListingWidget().getPath() ).value, "Name" )

		children = { c[-1] : c for c in widget.pathListingWidget().getPath().children() }
		folder = column.cellData( children["folder"] )
		self.assertEqual( folder.value, "folder" )
		self.assertEqual( folder.icon, "pathChooserFolder.png" )
		self.assertIsNotNone( GafferUI.Image._qtPixmapFromFile( "pathChooserFolder.png" ) )

		file = column.cellData( children["file.exr"] )
		self.assertEqual( file.value, "file.exr" )
		self.assertIsNone( file.icon )

		# Only file system paths get folder icons.
		self.assertIsNone( column.cellData( Gaffer.DictPath( { "a" : { "b" : 1 } }, "/a" ) ).icon )

	def testListingSplitContainer( self ) :

		# Clients such as the BrowserEditor resize the listing and preview by
		# finding the SplitContainer that holds them both, and nothing else.
		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( self.temporaryDirectory() ), previewTypes = [ "Details" ] )
		splitContainer = widget.pathListingWidget().ancestor( GafferUI.SplitContainer )
		self.assertEqual( len( splitContainer ), 2 )
		self.assertIs( splitContainer[0], widget.pathListingWidget() )

	def testPreviewTabsStayParented( self ) :

		# Removing and re-adding the preview tabs on each path change unparents
		# their widgets, which leaves GL previews black until the window is resized.

		directory = self.temporaryDirectory()
		for name in ( "a.txt", "b.txt" ) :
			( directory / name ).write_text( name )

		path = Gaffer.FileSystemPath( directory / "a.txt" )
		preview = GafferUI.CompoundPathPreview( path, childTypes = [ "Details" ] )
		tabbedContainer = preview._CompoundPathPreview__tabbedContainer
		self.assertEqual( len( tabbedContainer ), 1 )
		details = tabbedContainer[0]
		qtParent = details._qtWidget().parent()
		self.assertTrue( tabbedContainer.getTabVisible( details ) )

		for p, valid in ( ( "b.txt", True ), ( "", False ), ( "a.txt", True ) ) :
			path.setFromString( ( directory / p ).as_posix() if p else "/nonexistent/path" )
			self.assertEqual( details.isValid(), valid )
			self.assertEqual( tabbedContainer.getTabVisible( details ), valid )
			self.assertEqual( list( tabbedContainer ), [ details ] )
			self.assertTrue( details._qtWidget().parent() is qtParent )

	def testDialogueHasPreviews( self ) :

		dialogue = GafferUI.PathChooserDialogue( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		self.assertIsNotNone( dialogue.pathChooserWidget()._PathChooserWidget__previewWidget )

		dialogue = GafferUI.PathChooserDialogue( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertIsNone( dialogue.pathChooserWidget()._PathChooserWidget__previewWidget )

if __name__ == "__main__":
	unittest.main()
